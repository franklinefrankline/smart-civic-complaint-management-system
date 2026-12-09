"""
Production SMTP Email Delivery, OTP Verification, Password Reset Token,
and Delivery Status Tracking Service for Smart Civic Flow (SCF).
"""
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
import hashlib
import json
import os
import secrets
import smtplib
import ssl
import threading
import time
from flask import current_app, request, has_request_context
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.models.email_log import EmailDeliveryLog, OtpVerification, PasswordResetToken
from app.models.user import User
from app.services import email_templates


def _get_smtp_config():
    cfg = current_app.config if current_app else {}
    host = (cfg.get('SMTP_HOST') or '').strip()
    port = int(cfg.get('SMTP_PORT') or 587)
    user = (cfg.get('SMTP_USER') or '').strip()
    password = cfg.get('SMTP_PASSWORD') or ''
    if 'gmail.com' in host.lower() and password:
        password = ''.join(str(password).split())
    from_email = (cfg.get('SMTP_FROM_EMAIL') or user or 'scf.support12@gmail.com').strip()
    from_name = (cfg.get('SMTP_FROM_NAME') or 'SCF').strip()
    secure = str(cfg.get('SMTP_SECURE') or 'tls').strip().lower()
    timeout = int(cfg.get('SMTP_TIMEOUT') or 8)
    return {
        'host': host,
        'port': port,
        'user': user,
        'password': password,
        'from_email': from_email,
        'from_name': from_name,
        'secure': secure,
        'timeout': timeout,
    }


def _is_cfg_configured(cfg):
    if not cfg.get('host') or not cfg.get('from_email'):
        return False
    if 'gmail.com' in cfg['host'].lower() and not (cfg.get('user') and cfg.get('password')):
        return False
    return True


def is_smtp_configured():
    return _is_cfg_configured(_get_smtp_config())


def get_app_base_url():
    configured = (current_app.config.get('APP_BASE_URL') or '').strip().rstrip('/')
    if has_request_context():
        fwd_host = (request.headers.get('X-Forwarded-Host') or '').split(',')[0].strip().lower()
        host = (request.host or '').split(':')[0].lower()
        effective_host = fwd_host or host
        if (
            effective_host
            and effective_host not in ('localhost', '127.0.0.1')
            and not effective_host.endswith('.onrender.com')
        ):
            scheme = (request.headers.get('X-Forwarded-Proto') or request.scheme or 'https').split(',')[0].strip()
            return f"{scheme}://{effective_host}".rstrip('/')
    if configured:
        return configured
    return 'https://sccmt.vercel.app'


def _sanitize_error(err, smtp_cfg=None):
    msg = str(err or 'Unknown SMTP error')
    if smtp_cfg:
        for secret_val in (smtp_cfg.get('password'), smtp_cfg.get('user')):
            if secret_val and len(str(secret_val)) >= 3:
                msg = msg.replace(str(secret_val), '[REDACTED]')
    return msg[:480]


def _open_smtp_client(cfg, authenticate=True):
    host = cfg['host']
    port = cfg['port']
    secure = cfg['secure']
    timeout = cfg['timeout']

    use_ssl = secure in ('ssl', 'smtps', '465') or (secure in ('true', '1', 'yes') and port == 465)
    explicit_plain = secure in ('none', 'plain', '0', 'off')

    ssl_ctx = ssl.create_default_context()
    if use_ssl:
        client = smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl_ctx)
    else:
        client = smtplib.SMTP(host, port, timeout=timeout)
        client.ehlo()
        should_starttls = (not explicit_plain) and (
            secure in ('tls', 'starttls', 'true', '1', 'yes')
            or port == 587
            or client.has_extn('starttls')
        )
        if should_starttls and client.has_extn('starttls'):
            client.starttls(context=ssl_ctx)
            client.ehlo()

    if authenticate:
        _authenticate_smtp_client(client, cfg)
    return client


def _authenticate_smtp_client(client, cfg):
    if cfg['user'] and cfg['password']:
        if client.has_extn('auth') and 'PLAIN' in client.esmtp_features.get('auth', '').split():
            client.user, client.password = cfg['user'], cfg['password']
            code, resp = client.auth('PLAIN', client.auth_plain, initial_response_ok=True)
            if code not in (235, 503):
                raise smtplib.SMTPAuthenticationError(code, resp)
        else:
            client.login(cfg['user'], cfg['password'])


def classify_smtp_error(err_text):
    """Map raw sanitized SMTP exception strings to clear operational error categories."""
    low = (err_text or '').lower()
    if not low or low == 'none':
        return 'None'
    if 'not configured' in low or 'incomplete' in low or 'missing' in low:
        return 'Configuration Incomplete'
    if '535' in low or '5.7.8' in low or '5.7.0' in low or 'badcredentials' in low or 'authentication' in low or 'auth' in low:
        return 'Authentication Failed'
    if 'ssl' in low or 'tls' in low or 'certificate' in low or 'starttls' in low:
        return 'TLS / SSL Handshake Error'
    if 'refused' in low or '550' in low or '553' in low or 'recipient' in low:
        return 'Recipient Rejected'
    if 'timed out' in low or 'timeout' in low or 'connection' in low or '10061' in low or 'name resolution' in low or 'getaddrinfo' in low:
        return 'Connection / Timeout Error'
    return 'SMTP Delivery Error'


def probe_smtp_diagnostics(timeout_override=None):
    """
    Independently verify SMTP configuration, TCP/STARTTLS connection, and AUTH login.
    Never returns passwords, OTPs, or reset tokens.
    """
    cfg = _get_smtp_config()
    if timeout_override:
        cfg['timeout'] = int(timeout_override)
    if not _is_cfg_configured(cfg):
        msg = 'SMTP configuration is incomplete (SMTP_HOST / credentials missing).'
        return {
            'configured': False,
            'connected': False,
            'authenticated': False,
            'error_category': 'Configuration Incomplete',
            'message': msg,
        }

    connected = False
    try:
        with _open_smtp_client(cfg, authenticate=False) as client:
            code, _ = client.noop()
            connected = 200 <= code < 300
            if cfg['user'] and cfg['password']:
                try:
                    _authenticate_smtp_client(client, cfg)
                    auth_code, _ = client.noop()
                    auth_ok = 200 <= auth_code < 300
                    return {
                        'configured': True,
                        'connected': connected,
                        'authenticated': bool(auth_ok),
                        'error_category': 'None' if auth_ok else 'SMTP Delivery Error',
                        'message': f'SMTP connection and authentication verified (code {auth_code}).',
                    }
                except Exception as auth_exc:
                    err = _sanitize_error(auth_exc, cfg)
                    return {
                        'configured': True,
                        'connected': connected,
                        'authenticated': False,
                        'error_category': classify_smtp_error(err),
                        'message': err,
                    }
            return {
                'configured': True,
                'connected': connected,
                'authenticated': bool(connected),
                'error_category': 'None' if connected else 'SMTP Delivery Error',
                'message': f'SMTP connection verified (code {code}).',
            }
    except Exception as exc:
        err = _sanitize_error(exc, cfg)
        return {
            'configured': True,
            'connected': False,
            'authenticated': False,
            'error_category': classify_smtp_error(err),
            'message': err,
        }


def verify_smtp_connection(timeout_override=None):
    """Verify live SMTP connectivity, TLS handshake, and authentication without sending an email."""
    diag = probe_smtp_diagnostics(timeout_override=timeout_override)
    return bool(diag['connected'] and diag['authenticated']), diag['message']


def run_startup_smtp_verification(app, async_probe=False):
    """Verify SMTP connectivity during backend startup and record sanitized status on app.config."""
    def _execute_probe():
        with app.app_context():
            configured = is_smtp_configured()
            if not configured:
                status = {
                    'configured': False,
                    'connected': False,
                    'message': 'SMTP is not configured (set SMTP_HOST and SMTP_FROM_EMAIL).',
                    'checked_at': datetime.utcnow().isoformat() + 'Z',
                }
                app.config['SMTP_STARTUP_STATUS'] = status
                app.logger.info(status['message'])
                return status

            ok, msg = verify_smtp_connection(timeout_override=min(int(app.config.get('SMTP_TIMEOUT', 8) or 8), 5))
            status = {
                'configured': True,
                'connected': bool(ok),
                'message': msg,
                'checked_at': datetime.utcnow().isoformat() + 'Z',
            }
            app.config['SMTP_STARTUP_STATUS'] = status
            if ok:
                app.logger.info(f"Startup SMTP connectivity verified: {msg}")
            else:
                app.logger.warning(f"Startup SMTP verification failed: {msg}")
            return status

    if async_probe:
        with app.app_context():
            configured = is_smtp_configured()
            if not configured:
                return _execute_probe()
            is_serverless = bool(os.environ.get('VERCEL') and not os.environ.get('RENDER'))
            if is_serverless:
                app.config['SMTP_STARTUP_STATUS'] = {
                    'configured': True,
                    'connected': None,
                    'message': 'SMTP configured in serverless runtime (verify via /api/smtp-verify).',
                    'checked_at': datetime.utcnow().isoformat() + 'Z',
                }
                return app.config['SMTP_STARTUP_STATUS']
            app.config['SMTP_STARTUP_STATUS'] = {
                'configured': True,
                'connected': None,
                'message': 'Verifying SMTP connectivity in background...',
                'checked_at': datetime.utcnow().isoformat() + 'Z',
            }
        t = threading.Thread(target=_execute_probe, daemon=True)
        t.start()
        return app.config['SMTP_STARTUP_STATUS']

    return _execute_probe()


_NON_ROUTABLE_SEED_DOMAINS = frozenset({
    'civic.gov', 'gov.portal', 'test.gov', 'example.com', 'example.org', 'example.net',
})
_NON_ROUTABLE_SUFFIXES = ('.local', '.invalid', '.localhost', '.test', '.example')


def _is_non_routable_seed_recipient(recipient_email, cfg):
    """Prevent hard NXDOMAIN bounces when sending through live external SMTP hosts."""
    host = (cfg.get('host') or '').strip().lower()
    if host in ('', '127.0.0.1', 'localhost'):
        return False
    em = (recipient_email or '').strip().lower()
    if '@' not in em:
        return True
    domain = em.rsplit('@', 1)[-1]
    return domain in _NON_ROUTABLE_SEED_DOMAINS or domain.endswith(_NON_ROUTABLE_SUFFIXES)


def _build_mime_message(cfg, recipient_email, subject, html_body, text_body):
    msg = EmailMessage()
    msg['Subject'] = subject
    from_header = formataddr((cfg['from_name'], cfg['from_email']))
    msg['From'] = from_header
    msg['Reply-To'] = from_header
    msg['To'] = recipient_email
    msg['Date'] = formatdate(localtime=True)
    sender_domain = cfg['from_email'].split('@')[-1] if '@' in cfg['from_email'] else 'gmail.com'
    msg['Message-ID'] = make_msgid(domain=sender_domain)
    msg.set_content(text_body or '', subtype='plain', charset='utf-8', cte='quoted-printable')
    msg.add_alternative(html_body or '', subtype='html', charset='utf-8', cte='quoted-printable')
    return msg


def _send_via_smtp(cfg, recipient_email, subject, html_body, text_body, client=None):
    msg = _build_mime_message(cfg, recipient_email, subject, html_body, text_body)
    raw_bytes = msg.as_bytes()
    if client is not None:
        refused = client.sendmail(cfg['from_email'], [recipient_email], raw_bytes)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)
        return
    with _open_smtp_client(cfg) as owned_client:
        refused = owned_client.sendmail(cfg['from_email'], [recipient_email], raw_bytes)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)


def _deliver_log_entry(log_id, html_body, text_body, max_attempts=1, client=None):
    log_row = EmailDeliveryLog.query.get(log_id)
    if not log_row:
        return False, 'Email log record missing.'

    cfg = _get_smtp_config()
    if _is_non_routable_seed_recipient(log_row.recipient_email, cfg):
        log_row.status = 'Skipped'
        log_row.error_message = 'Skipped non-routable seed/demo domain to prevent NXDOMAIN hard bounce.'
        db.session.commit()
        current_app.logger.info(
            f"Skipped non-routable seed recipient [event={log_row.event_type}, recipient={log_row.recipient_email}]"
        )
        return True, None

    if not _is_cfg_configured(cfg):
        log_row.status = 'Failed'
        log_row.attempts = (log_row.attempts or 0) + 1
        log_row.error_message = 'SMTP server is not configured.'
        db.session.commit()
        return False, 'Email delivery service is not configured.'

    attempts_budget = max(1, int(max_attempts or 1))
    last_err = None
    for attempt in range(1, attempts_budget + 1):
        log_row.attempts = (log_row.attempts or 0) + 1
        try:
            _send_via_smtp(cfg, log_row.recipient_email, log_row.subject, html_body, text_body, client=client)
            log_row.status = 'Sent'
            log_row.sent_at = datetime.utcnow()
            log_row.error_message = None
            db.session.commit()
            current_app.logger.info(
                f"Email sent [event={log_row.event_type}, recipient={log_row.recipient_email}, log_id={log_row.id}]"
            )
            return True, None
        except smtplib.SMTPAuthenticationError as exc:
            last_err = _sanitize_error(exc, cfg)
            break
        except smtplib.SMTPRecipientsRefused as exc:
            last_err = _sanitize_error(exc, cfg)
            break
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, TimeoutError, OSError, smtplib.SMTPException) as exc:
            last_err = _sanitize_error(exc, cfg)
            client = None
            if attempt < attempts_budget:
                time.sleep(0.15)

    log_row.status = 'Failed'
    log_row.error_message = last_err or 'SMTP delivery failed.'
    db.session.commit()
    current_app.logger.warning(
        f"Email delivery failed [event={log_row.event_type}, recipient={log_row.recipient_email}, log_id={log_row.id}]: {log_row.error_message}"
    )
    return False, 'Unable to deliver email through SMTP server right now.'


def _deliver_log_batch(batch_records):
    """Send multiple EmailDeliveryLog entries over a single shared SMTP TLS/AUTH connection."""
    cfg = _get_smtp_config()
    if not _is_cfg_configured(cfg):
        for log_id, _html, _text in batch_records:
            _deliver_log_entry(log_id, _html, _text, max_attempts=1)
        return

    shared_client = None
    try:
        try:
            shared_client = _open_smtp_client(cfg)
        except Exception:
            shared_client = None
        for log_id, html_body, text_body in batch_records:
            ok, _err = _deliver_log_entry(
                log_id,
                html_body,
                text_body,
                max_attempts=2 if shared_client is None else 1,
                client=shared_client,
            )
            if not ok:
                shared_client = None
    finally:
        if shared_client is not None:
            try:
                shared_client.quit()
            except Exception:
                pass


def dispatch_email(
    *,
    recipient_email: str,
    event_type: str,
    subject: str,
    html_body: str,
    text_body: str,
    recipient_user_id: int = None,
    complaint_id: int = None,
    dedupe_key: str = None,
    async_send: bool = False,
):
    """
    Create EmailDeliveryLog record ('Pending') and deliver via SMTP either synchronously
    or in a background thread with app context. Deduplicates identical recent events.
    """
    clean_email = (recipient_email or '').strip().lower()
    if not clean_email or '@' not in clean_email:
        return False, 'Invalid recipient email address.'

    # Duplicate prevention within 120s window
    if dedupe_key:
        cutoff = datetime.utcnow() - timedelta(seconds=120)
        existing = EmailDeliveryLog.query.filter(
            EmailDeliveryLog.recipient_email == clean_email,
            EmailDeliveryLog.dedupe_key == dedupe_key,
            EmailDeliveryLog.status.in_(['Pending', 'Sent']),
            EmailDeliveryLog.created_at >= cutoff,
        ).first()
        if existing:
            return True, None

    log_row = EmailDeliveryLog(
        recipient_email=clean_email,
        recipient_user_id=recipient_user_id,
        complaint_id=complaint_id,
        event_type=event_type,
        subject=(subject or '')[:255],
        status='Pending',
        attempts=0,
        dedupe_key=dedupe_key[:128] if dedupe_key else None,
    )
    db.session.add(log_row)
    db.session.commit()
    log_id = log_row.id

    is_serverless = bool(os.environ.get('VERCEL') and not os.environ.get('RENDER'))
    force_sync = bool(current_app.config.get('TESTING') or current_app.config.get('EMAIL_SYNC_IN_TESTS') or is_serverless)
    if async_send and not force_sync and is_smtp_configured():
        app_obj = current_app._get_current_object()

        def _bg_worker():
            with app_obj.app_context():
                try:
                    _deliver_log_entry(log_id, html_body, text_body, max_attempts=2)
                except Exception as exc:
                    app_obj.logger.warning(f"Background email dispatch error: {_sanitize_error(exc)}")

        t = threading.Thread(target=_bg_worker, daemon=True)
        t.start()
        return True, None

    return _deliver_log_entry(log_id, html_body, text_body, max_attempts=1)


def dispatch_email_batch(items, async_send: bool = True):
    """Queue and deliver multiple notification emails cleanly, reusing 1 SMTP connection."""
    batch_records = []
    cutoff = datetime.utcnow() - timedelta(seconds=120)
    for item in items or []:
        clean_email = (item.get('recipient_email') or '').strip().lower()
        if not clean_email or '@' not in clean_email:
            continue
        dedupe_key = item.get('dedupe_key')
        if dedupe_key:
            existing = EmailDeliveryLog.query.filter(
                EmailDeliveryLog.recipient_email == clean_email,
                EmailDeliveryLog.dedupe_key == dedupe_key,
                EmailDeliveryLog.status.in_(['Pending', 'Sent']),
                EmailDeliveryLog.created_at >= cutoff,
            ).first()
            if existing:
                continue
        log_row = EmailDeliveryLog(
            recipient_email=clean_email,
            recipient_user_id=item.get('recipient_user_id'),
            complaint_id=item.get('complaint_id'),
            event_type=item['event_type'],
            subject=(item.get('subject') or '')[:255],
            status='Pending',
            attempts=0,
            dedupe_key=dedupe_key[:128] if dedupe_key else None,
        )
        db.session.add(log_row)
        db.session.flush()
        batch_records.append((clean_email, log_row.id, item['html_body'], item['text_body']))

    if not batch_records:
        return []
    db.session.commit()

    payload = [(lid, h, t) for (_em, lid, h, t) in batch_records]
    is_serverless = bool(os.environ.get('VERCEL') and not os.environ.get('RENDER'))
    force_sync = bool(current_app.config.get('TESTING') or current_app.config.get('EMAIL_SYNC_IN_TESTS') or is_serverless)
    if async_send and not force_sync and is_smtp_configured():
        app_obj = current_app._get_current_object()

        def _bg_batch():
            with app_obj.app_context():
                try:
                    _deliver_log_batch(payload)
                except Exception as exc:
                    app_obj.logger.warning(f"Background batch email error: {_sanitize_error(exc)}")

        t = threading.Thread(target=_bg_batch, daemon=True)
        t.start()
        return [(em, True, None) for (em, _lid, _h, _t) in batch_records]

    _deliver_log_batch(payload)
    return [(em, True, None) for (em, _lid, _h, _t) in batch_records]


# ---------------------------------------------------------------------------
# OTP Generation, Rate Limiting, Resend Cooldown & Verification
# ---------------------------------------------------------------------------

def generate_and_send_otp(user=None, purpose='verify_email', pending_user_data=None, is_resend=False):
    """
    Generate a 6-digit OTP, store its cryptographic hash with expiry & cooldown
    (plus optional deferred registration payload), and send via real SMTP.
    """
    if user is not None:
        clean_email = (user.email or '').strip().lower()
        full_name = user.full_name
        user_id = user.id
        pending_json = None
    elif pending_user_data and pending_user_data.get('email'):
        clean_email = (pending_user_data.get('email') or '').strip().lower()
        full_name = pending_user_data.get('full_name') or 'Citizen'
        user_id = None
        pending_json = json.dumps(pending_user_data)
    else:
        return False, 'Account email address is missing.', 0

    if not clean_email:
        return False, 'Account email address is missing.', 0

    now = datetime.utcnow()
    cooldown = int(current_app.config.get('OTP_RESEND_COOLDOWN_SECONDS', 60))
    expiry_secs = int(current_app.config.get('OTP_EXPIRY_SECONDS', 600))

    latest = (
        OtpVerification.query.filter_by(email=clean_email, purpose=purpose)
        .order_by(OtpVerification.id.desc())
        .first()
    )
    if latest and latest.consumed_at is None and latest.last_sent_at:
        elapsed = (now - latest.last_sent_at).total_seconds()
        if elapsed < cooldown:
            wait_secs = max(1, int(cooldown - elapsed))
            return False, f'Please wait {wait_secs} seconds before requesting a new OTP.', wait_secs

    # Rate limit: max 6 OTP sends in last 60 minutes per email/purpose
    one_hour_ago = now - timedelta(hours=1)
    recent_count = OtpVerification.query.filter(
        OtpVerification.email == clean_email,
        OtpVerification.purpose == purpose,
        OtpVerification.created_at >= one_hour_ago,
    ).count()
    if recent_count >= 6:
        return False, 'Too many OTP requests. Please wait before trying again.', cooldown

    # Invalidate older active OTPs for this email & purpose so only latest code works
    OtpVerification.query.filter(
        OtpVerification.email == clean_email,
        OtpVerification.purpose == purpose,
        OtpVerification.consumed_at.is_(None),
    ).update({'consumed_at': now})

    otp_code = f"{secrets.randbelow(1000000):06d}"
    otp_rec = OtpVerification(
        user_id=user_id,
        email=clean_email,
        purpose=purpose,
        otp_hash=generate_password_hash(otp_code),
        pending_payload=pending_json,
        expires_at=now + timedelta(seconds=expiry_secs),
        attempts=0,
        max_attempts=5,
        resend_count=(latest.resend_count + 1) if latest else 0,
        last_sent_at=now,
    )
    db.session.add(otp_rec)
    db.session.commit()

    ok, err = send_otp_email(
        recipient_email=clean_email,
        full_name=full_name,
        otp_code=otp_code,
        expiry_minutes=max(1, expiry_secs // 60),
        user_id=user_id,
        purpose=purpose,
        is_resend=is_resend,
    )
    if not ok:
        if user_id is None:
            db.session.delete(otp_rec)
        else:
            otp_rec.consumed_at = datetime.utcnow()
        db.session.commit()
        return False, err or 'Failed to send verification email.', 0

    return True, 'Verification OTP sent to your email address.', cooldown


def verify_otp_code(email: str, otp_code: str, purpose='verify_email'):
    """
    Verify 6-digit OTP securely, enforcing expiry, attempt limits, and single-use.
    If registration was deferred until OTP verification, creates the User record only now.
    """
    clean_email = (email or '').strip().lower()
    clean_otp = (otp_code or '').strip()
    if not clean_email or not clean_otp or len(clean_otp) != 6 or not clean_otp.isdigit():
        return False, 'Please enter a valid 6-digit OTP code.', None

    now = datetime.utcnow()
    rec = (
        OtpVerification.query.filter(
            OtpVerification.email == clean_email,
            OtpVerification.purpose == purpose,
            OtpVerification.consumed_at.is_(None),
        )
        .order_by(OtpVerification.id.desc())
        .first()
    )
    if not rec:
        return False, 'No active verification OTP found. Please request a new OTP.', None

    if rec.expires_at < now:
        rec.consumed_at = now
        db.session.commit()
        return False, 'This OTP has expired. Please request a new OTP.', None

    if rec.attempts >= rec.max_attempts:
        rec.consumed_at = now
        db.session.commit()
        return False, 'Maximum OTP verification attempts exceeded. Please request a new OTP.', None

    if not check_password_hash(rec.otp_hash, clean_otp):
        rec.attempts += 1
        if rec.attempts >= rec.max_attempts:
            rec.consumed_at = now
        db.session.commit()
        remaining = max(0, rec.max_attempts - rec.attempts)
        if remaining == 0:
            return False, 'Incorrect OTP entered too many times. Please request a new OTP.', None
        return False, f'Invalid OTP code. {remaining} attempt(s) remaining.', None

    # Valid OTP: consume immediately to prevent replay
    rec.consumed_at = now
    user = User.query.get(rec.user_id) if rec.user_id else User.query.filter_by(email=clean_email).first()

    if user is None and rec.pending_payload:
        try:
            data = json.loads(rec.pending_payload)
        except Exception:
            data = None
        if not data or not data.get('email') or not data.get('password_hash'):
            db.session.commit()
            return False, 'Registration session data invalid. Please register again.', None

        from app.services.user_service import check_duplicate_user_contacts
        dup_msg, _dup_field, norm_email, norm_mobile = check_duplicate_user_contacts(
            data.get('email'), data.get('mobile_number')
        )
        if dup_msg:
            db.session.commit()
            return False, dup_msg, None

        user = User(
            role='citizen',
            full_name=data.get('full_name') or 'Citizen',
            email=norm_email,
            mobile_number=norm_mobile,
            address=data.get('address') or None,
            city=data.get('city') or 'City Centre',
            ward_number=data.get('ward_number') or 'Ward 1',
            preferred_language=data.get('preferred_language') or 'en',
            is_active=True,
            is_email_verified=True,
        )
        user.password_hash = data['password_hash']
        try:
            db.session.add(user)
            db.session.flush()
            rec.user_id = user.id
            rec.pending_payload = None
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return False, 'An account with these details already exists. Please sign in.', None
        return True, 'Email verified and account created successfully!', user

    if user:
        user.is_email_verified = True
    db.session.commit()
    return True, 'Email verified successfully!', user


# ---------------------------------------------------------------------------
# Secure Password Reset Token Helpers
# ---------------------------------------------------------------------------

def _hash_token(raw_token: str) -> str:
    return hashlib.sha256((raw_token or '').encode('utf-8')).hexdigest()


def create_password_reset_token(user):
    """Create a single-use cryptographic password reset token and invalidate older tokens."""
    now = datetime.utcnow()
    expiry_secs = int(current_app.config.get('PASSWORD_RESET_EXPIRY_SECONDS', 1800))

    PasswordResetToken.query.filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None),
    ).update({'used_at': now})

    raw_token = secrets.token_urlsafe(32)
    token_row = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw_token),
        expires_at=now + timedelta(seconds=expiry_secs),
    )
    db.session.add(token_row)
    db.session.commit()
    return raw_token, max(1, expiry_secs // 60)


def validate_password_reset_token(raw_token: str):
    if not raw_token or len(raw_token.strip()) < 20:
        return None, 'Invalid password reset link.'
    token_row = PasswordResetToken.query.filter_by(token_hash=_hash_token(raw_token.strip())).first()
    if not token_row:
        return None, 'This password reset link is invalid.'
    if token_row.used_at is not None:
        return None, 'This password reset link has already been used.'
    if token_row.expires_at < datetime.utcnow():
        return None, 'This password reset link has expired. Please request a new one.'
    user = User.query.get(token_row.user_id)
    if not user or not user.is_active:
        return None, 'Account is unavailable for password reset.'
    return token_row, None


# ---------------------------------------------------------------------------
# Named Email Trigger Functions (Snake-case + CamelCase Aliases)
# ---------------------------------------------------------------------------

def send_otp_email(recipient_email, full_name, otp_code, expiry_minutes=10, user_id=None, purpose='verify_email', is_resend=False):
    base_url = get_app_base_url()
    if is_resend or purpose == 'resend_email':
        subject, html, text = email_templates.render_resend_otp_email(
            full_name=full_name,
            otp_code=otp_code,
            expiry_minutes=expiry_minutes,
            base_url=base_url,
            recipient_email=recipient_email,
        )
    else:
        subject, html, text = email_templates.render_otp_email(
            full_name=full_name,
            otp_code=otp_code,
            expiry_minutes=expiry_minutes,
            base_url=base_url,
            purpose=purpose,
            recipient_email=recipient_email,
        )
    return dispatch_email(
        recipient_email=recipient_email,
        recipient_user_id=user_id,
        event_type='otp_verification',
        subject=subject,
        html_body=html,
        text_body=text,
        async_send=False,
    )


def send_account_verified_email(user):
    if not user or not user.email:
        return False, 'No user email.'
    base_url = get_app_base_url()
    subject, html, text = email_templates.render_account_verified_email(
        full_name=user.full_name,
        email=user.email,
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=user.email,
        recipient_user_id=user.id,
        event_type='account_verified',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"verified:{user.id}",
        async_send=True,
    )


def send_password_reset_email(user, reset_url, expiry_minutes=30):
    if not user or not user.email:
        return False, 'No user email.'
    base_url = get_app_base_url()
    subject, html, text = email_templates.render_password_reset_email(
        full_name=user.full_name,
        reset_url=reset_url,
        expiry_minutes=expiry_minutes,
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=user.email,
        recipient_user_id=user.id,
        event_type='password_reset',
        subject=subject,
        html_body=html,
        text_body=text,
        async_send=False,
    )


def send_password_changed_email(user, changed_at=None, async_send=True):
    if not user or not user.email:
        return False, 'No user email.'
    base_url = get_app_base_url()
    ts = changed_at or datetime.utcnow()
    subject, html, text = email_templates.render_password_changed_email(
        full_name=user.full_name,
        email=user.email,
        changed_at=ts,
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=user.email,
        recipient_user_id=user.id,
        event_type='password_changed',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"pw_changed:{user.id}:{ts.strftime('%Y%m%d%H%M')}",
        async_send=async_send,
    )


def _citizen_track_url(complaint):
    base_url = get_app_base_url()
    return f"{base_url}/track?ref={complaint.complaint_ref}"


def send_complaint_registered_email(complaint, async_send=True):
    if not complaint or not complaint.citizen or not complaint.citizen.email:
        return False, 'Citizen email unavailable.'
    base_url = get_app_base_url()
    dept_name = complaint.department.name if complaint.department else 'Pending Routing'
    cat_name = complaint.category.name if complaint.category else 'General Civic'
    subject, html, text = email_templates.render_complaint_registered_email(
        citizen_name=complaint.citizen.full_name,
        complaint_ref=complaint.complaint_ref,
        category_name=cat_name,
        department_name=dept_name,
        title=complaint.title,
        description=complaint.description,
        submitted_at=complaint.created_at,
        status=complaint.status,
        track_url=_citizen_track_url(complaint),
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=complaint.citizen.email,
        recipient_user_id=complaint.citizen_id,
        complaint_id=complaint.id,
        event_type='complaint_registered',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"comp_reg:{complaint.id}",
        async_send=async_send,
    )


def send_complaint_assigned_email(complaint, assignee_label=None, assigned_at=None, async_send=True):
    if not complaint or not complaint.citizen or not complaint.citizen.email:
        return False, 'Citizen email unavailable.'
    base_url = get_app_base_url()
    dept_name = complaint.department.name if complaint.department else 'Municipal Department'
    if not assignee_label:
        if complaint.assigned_worker:
            assignee_label = f"Field Technician: {complaint.assigned_worker.full_name}"
        elif complaint.assigned_officer:
            assignee_label = f"Department Officer: {complaint.assigned_officer.full_name}"
        else:
            assignee_label = dept_name

    subject, html, text = email_templates.render_complaint_assigned_email(
        citizen_name=complaint.citizen.full_name,
        complaint_ref=complaint.complaint_ref,
        department_name=dept_name,
        assignee_label=assignee_label,
        assigned_at=assigned_at or datetime.utcnow(),
        status=complaint.status,
        track_url=_citizen_track_url(complaint),
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=complaint.citizen.email,
        recipient_user_id=complaint.citizen_id,
        complaint_id=complaint.id,
        event_type='complaint_assigned',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"comp_assign:{complaint.id}:{complaint.status}:{assignee_label}",
        async_send=async_send,
    )


def send_complaint_status_updated_email(complaint, previous_status, new_status, remarks='', updated_at=None, async_send=True):
    if not complaint or not complaint.citizen or not complaint.citizen.email:
        return False, 'Citizen email unavailable.'
    base_url = get_app_base_url()
    subject, html, text = email_templates.render_complaint_status_updated_email(
        citizen_name=complaint.citizen.full_name,
        complaint_ref=complaint.complaint_ref,
        previous_status=previous_status,
        new_status=new_status,
        remarks=remarks,
        updated_at=updated_at or datetime.utcnow(),
        track_url=_citizen_track_url(complaint),
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=complaint.citizen.email,
        recipient_user_id=complaint.citizen_id,
        complaint_id=complaint.id,
        event_type='complaint_status_updated',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"comp_status:{complaint.id}:{previous_status}:{new_status}",
        async_send=async_send,
    )


def send_complaint_resolved_email(complaint, officer_remarks='', completed_at=None, async_send=True):
    if not complaint or not complaint.citizen or not complaint.citizen.email:
        return False, 'Citizen email unavailable.'
    base_url = get_app_base_url()
    dept_name = complaint.department.name if complaint.department else 'Civic Department'
    feedback_url = f"{base_url}/citizen/complaints/{complaint.id}"
    subject, html, text = email_templates.render_complaint_resolved_email(
        citizen_name=complaint.citizen.full_name,
        complaint_ref=complaint.complaint_ref,
        title=complaint.title,
        department_name=dept_name,
        completed_at=completed_at or complaint.resolved_at or datetime.utcnow(),
        officer_remarks=officer_remarks or complaint.verification_remarks or '',
        feedback_url=feedback_url,
        track_url=_citizen_track_url(complaint),
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=complaint.citizen.email,
        recipient_user_id=complaint.citizen_id,
        complaint_id=complaint.id,
        event_type='complaint_resolved',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"comp_resolved:{complaint.id}:{complaint.reopened_count or 0}",
        async_send=async_send,
    )


def send_complaint_reopened_email(complaint, reopen_reason='', updated_at=None, async_send=True):
    if not complaint or not complaint.citizen or not complaint.citizen.email:
        return False, 'Citizen email unavailable.'
    base_url = get_app_base_url()
    dept_name = complaint.department.name if complaint.department else 'Civic Department'
    subject, html, text = email_templates.render_complaint_reopened_email(
        recipient_name=complaint.citizen.full_name,
        complaint_ref=complaint.complaint_ref,
        reopen_reason=reopen_reason or complaint.reopen_reason or 'Citizen requested reinspection.',
        department_name=dept_name,
        updated_at=updated_at or datetime.utcnow(),
        track_url=_citizen_track_url(complaint),
        base_url=base_url,
    )
    return dispatch_email(
        recipient_email=complaint.citizen.email,
        recipient_user_id=complaint.citizen_id,
        complaint_id=complaint.id,
        event_type='complaint_reopened',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=f"comp_reopened:{complaint.id}:{complaint.reopened_count or 1}",
        async_send=async_send,
    )


def send_admin_notification_email(
    recipients,
    *,
    event_category: str,
    alert_title: str,
    alert_summary: str,
    complaint=None,
    actor_name: str = '',
    details_note: str = '',
    action_path: str = '',
    action_label: str = 'Open in Portal',
    async_send: bool = True,
):
    """Send role-appropriate operational alerts to specific User objects or list of Users."""
    if not recipients:
        return []
    if not isinstance(recipients, (list, tuple, set)):
        recipients = [recipients]

    base_url = get_app_base_url()
    dept_name = complaint.department.name if (complaint and complaint.department) else ''
    comp_ref = complaint.complaint_ref if complaint else ''
    comp_id = complaint.id if complaint else None
    comp_status = complaint.status if complaint else ''
    comp_priority = complaint.priority if complaint else ''

    seen_emails = set()
    batch_items = []
    for rec in recipients:
        if not rec or not getattr(rec, 'email', None) or not getattr(rec, 'is_active', True):
            continue
        em = rec.email.strip().lower()
        if em in seen_emails:
            continue
        seen_emails.add(em)

        role = getattr(rec, 'role', 'admin')
        if action_path:
            target_path = action_path
        elif comp_id:
            if role == 'officer':
                target_path = f"/officer/complaints/{comp_id}"
            elif role == 'worker':
                target_path = f"/worker/tasks/{comp_id}"
            elif role == 'admin':
                target_path = f"/admin/complaints/{comp_id}"
            else:
                target_path = f"/citizen/complaints/{comp_id}"
        else:
            target_path = f"/{role}/dashboard" if role in ('admin', 'officer', 'worker', 'citizen') else '/'

        if role == 'officer':
            subject, html, text = email_templates.render_officer_notification_email(
                recipient_name=rec.full_name,
                event_category=event_category,
                alert_title=alert_title,
                alert_summary=alert_summary,
                complaint_ref=comp_ref,
                department_name=dept_name,
                status=comp_status,
                priority=comp_priority,
                actor_name=actor_name,
                details_note=details_note,
                action_url=f"{base_url}{target_path}",
                action_label=action_label,
                base_url=base_url,
            )
        elif role == 'worker':
            subject, html, text = email_templates.render_worker_notification_email(
                recipient_name=rec.full_name,
                event_category=event_category,
                alert_title=alert_title,
                alert_summary=alert_summary,
                complaint_ref=comp_ref,
                department_name=dept_name,
                status=comp_status,
                priority=comp_priority,
                actor_name=actor_name,
                details_note=details_note,
                action_url=f"{base_url}{target_path}",
                action_label=action_label,
                base_url=base_url,
            )
        else:
            subject, html, text = email_templates.render_admin_notification_email(
                recipient_name=rec.full_name,
                recipient_role=role,
                event_category=event_category,
                alert_title=alert_title,
                alert_summary=alert_summary,
                complaint_ref=comp_ref,
                department_name=dept_name,
                status=comp_status,
                priority=comp_priority,
                actor_name=actor_name,
                details_note=details_note,
                action_url=f"{base_url}{target_path}",
                action_label=action_label,
                base_url=base_url,
            )
        batch_items.append({
            'recipient_email': em,
            'recipient_user_id': rec.id,
            'complaint_id': comp_id,
            'event_type': f"ops_{event_category}",
            'subject': subject,
            'html_body': html,
            'text_body': text,
            'dedupe_key': f"ops:{event_category}:{comp_id or 0}:{rec.id}:{comp_status}",
        })
    return dispatch_email_batch(batch_items, async_send=async_send)


def notify_admins_by_email(**kwargs):
    admins = User.query.filter_by(role='admin', is_active=True).all()
    return send_admin_notification_email(admins, **kwargs)


def notify_complaint_officers_by_email(complaint, **kwargs):
    officers = []
    if complaint.assigned_officer_id:
        off = User.query.filter_by(id=complaint.assigned_officer_id, role='officer', is_active=True).first()
        if off:
            officers.append(off)
    elif complaint.department_id:
        officers = User.query.filter_by(role='officer', department_id=complaint.department_id, is_active=True).all()
    return send_admin_notification_email(officers, complaint=complaint, **kwargs)


def get_email_diagnostics_summary(run_live_probe=False):
    """Build sanitized admin email diagnostics snapshot without leaking secrets, OTPs, or reset tokens."""
    cfg = _get_smtp_config()
    env_name = 'Production' if current_app.config.get('IS_CLOUD') else 'Local'
    if run_live_probe:
        probe = probe_smtp_diagnostics(timeout_override=min(int(cfg.get('timeout') or 15), 8))
    else:
        startup = current_app.config.get('SMTP_STARTUP_STATUS') or {}
        if startup:
            ok = bool(startup.get('connected'))
            probe = {
                'configured': bool(startup.get('configured')),
                'connected': ok,
                'authenticated': ok,
                'error_category': 'None' if ok else classify_smtp_error(startup.get('message', '')),
                'message': startup.get('message', ''),
            }
        else:
            configured = _is_cfg_configured(cfg)
            probe = {
                'configured': configured,
                'connected': None,
                'authenticated': None,
                'error_category': 'None' if configured else 'Configuration Incomplete',
                'message': 'SMTP configured; click Verify Connection to run live handshake probe.' if configured else 'SMTP configuration is incomplete.',
            }

    last_submission = EmailDeliveryLog.query.order_by(EmailDeliveryLog.id.desc()).first()
    last_success = EmailDeliveryLog.query.filter_by(status='Sent').order_by(EmailDeliveryLog.sent_at.desc(), EmailDeliveryLog.id.desc()).first()
    last_failure = EmailDeliveryLog.query.filter_by(status='Failed').order_by(EmailDeliveryLog.created_at.desc(), EmailDeliveryLog.id.desc()).first()

    err_category = probe.get('error_category', 'None')
    if err_category == 'None' and last_failure and (not last_success or (last_failure.id > last_success.id)):
        err_category = classify_smtp_error(last_failure.error_message or '')

    secure_mode = 'SSL (465)' if (cfg['secure'] in ('ssl', 'smtps', '465') or (cfg['secure'] in ('true', '1', 'yes') and cfg['port'] == 465)) else ('Plain' if cfg['secure'] in ('none', 'plain', '0', 'off') else 'STARTTLS (587)')
    return {
        'environment': env_name,
        'sender_identity': f"{cfg['from_name']} <{cfg['from_email']}>" if cfg['from_email'] else cfg['from_name'],
        'smtp_endpoint': f"{cfg['host']}:{cfg['port']} ({secure_mode})" if cfg['host'] else 'Not Configured',
        'configured': bool(probe.get('configured')),
        'connected': probe.get('connected'),
        'authenticated': probe.get('authenticated'),
        'probe_message': probe.get('message', ''),
        'error_category': err_category,
        'last_submission_at': last_submission.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if (last_submission and last_submission.created_at) else None,
        'last_submission_status': last_submission.status if last_submission else None,
        'last_success_at': (last_success.sent_at or last_success.created_at).strftime('%Y-%m-%d %H:%M:%S UTC') if last_success else None,
        'last_success_recipient': last_success.recipient_email if last_success else None,
        'last_failure_at': last_failure.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if (last_failure and last_failure.created_at) else None,
        'last_failure_error': last_failure.error_message if last_failure else None,
    }


def send_admin_test_email(recipient_email, triggered_by_user=None):
    """Send a real diagnostic test email synchronously to an authorized test recipient."""
    clean_email = (recipient_email or '').strip().lower()
    if not clean_email or '@' not in clean_email or len(clean_email) > 150:
        return False, 'Please provide a valid recipient email address.'
    if not is_smtp_configured():
        return False, 'SMTP email service is not configured on the backend.'

    env_name = 'Production' if current_app.config.get('IS_CLOUD') else 'Local'
    base_url = get_app_base_url()
    actor_name = getattr(triggered_by_user, 'full_name', None) or 'Administrator'
    cfg = _get_smtp_config()
    now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')

    subject = f'SCF SMTP Diagnostic Test ({env_name})'
    _subj, html, text = email_templates.render_admin_notification_email(
        recipient_name=actor_name,
        recipient_role='admin',
        event_category='status_changed',
        alert_title=f'SMTP Diagnostic Verification ({env_name})',
        alert_summary=f'Live SMTP delivery test triggered by {actor_name} from the {env_name} SCF backend using sender {cfg["from_name"]} <{cfg["from_email"]}>.',
        complaint_ref=f'DIAG-{datetime.utcnow().strftime("%Y%m%d%H%M%S")}',
        department_name='System Administration',
        status='Verified',
        priority='medium',
        actor_name=actor_name,
        details_note=f'Generated at {now_str}. SMTP server acceptance confirms transport and authentication succeeded; confirm receipt in {clean_email} inbox/spam to verify end-to-end delivery.',
        action_url=f'{base_url}/admin/settings',
        action_label='Open Admin Diagnostics',
        base_url=base_url,
    )
    ok, err = dispatch_email(
        recipient_email=clean_email,
        recipient_user_id=getattr(triggered_by_user, 'id', None),
        event_type='admin_smtp_test',
        subject=subject,
        html_body=html,
        text_body=text,
        dedupe_key=None,
        async_send=False,
    )
    if ok:
        return True, f'SMTP server accepted test email for {clean_email}. Check recipient inbox/spam to confirm final inbox delivery.'
    latest_fail = EmailDeliveryLog.query.filter_by(recipient_email=clean_email, event_type='admin_smtp_test', status='Failed').order_by(EmailDeliveryLog.id.desc()).first()
    reason = latest_fail.error_message if (latest_fail and latest_fail.error_message) else (err or 'SMTP delivery failed.')
    return False, f'SMTP rejected or could not send test email: {reason}'


# Exact camelCase aliases required by specification
sendOtpEmail = send_otp_email
sendPasswordResetEmail = send_password_reset_email
sendPasswordChangedEmail = send_password_changed_email
sendComplaintRegisteredEmail = send_complaint_registered_email
sendComplaintAssignedEmail = send_complaint_assigned_email
sendComplaintStatusUpdatedEmail = send_complaint_status_updated_email
sendComplaintResolvedEmail = send_complaint_resolved_email
sendComplaintReopenedEmail = send_complaint_reopened_email
sendAdminNotificationEmail = send_admin_notification_email

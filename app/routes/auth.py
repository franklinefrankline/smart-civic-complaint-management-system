from datetime import datetime
import json
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, g, jsonify, current_app
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash
from app import db
from app.models.user import User
from app.models.email_log import OtpVerification
from app.utils.helpers import validate_email, validate_mobile_number, validate_password_strength
from app.utils.decorators import _is_api_or_ajax
from app.services.audit_service import log_action
from app.services.user_service import check_duplicate_user_contacts, resolve_duplicate_integrity_error, duplicate_title_for_field
from app.services.email_service import (
    is_smtp_configured,
    generate_and_send_otp,
    verify_otp_code,
    create_password_reset_token,
    validate_password_reset_token,
    get_app_base_url,
    send_account_verified_email,
    send_password_reset_email,
    send_password_changed_email,
)

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        role = session.get('user_role')
        role_dashboards = {
            'admin': 'admin.dashboard',
            'officer': 'officer.dashboard',
            'worker': 'worker.dashboard',
            'citizen': 'citizen.dashboard'
        }
        return redirect(url_for(role_dashboards.get(role, 'public.index')))
        
    if request.method == 'POST':
        login_id = request.form.get('login_id', '').strip()
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember'))
        
        if not login_id or not password:
            flash("Please enter both your email/mobile and password.", "danger")
            return render_template('public/login.html', login_id=login_id)
            
        # Search by email or mobile number
        user = User.query.filter(
            (User.email == login_id.lower()) | (User.mobile_number == login_id)
        ).first()

        if not user:
            pending_otp = (
                OtpVerification.query.filter(
                    OtpVerification.email == login_id.lower(),
                    OtpVerification.purpose == 'verify_email',
                    OtpVerification.consumed_at.is_(None),
                    OtpVerification.pending_payload.isnot(None),
                )
                .order_by(OtpVerification.id.desc())
                .first()
            )
            if pending_otp and is_smtp_configured():
                session['pending_otp_email'] = pending_otp.email
                flash("Please verify your email OTP first to create and activate your account.", "warning")
                return redirect(url_for('auth.verify_otp', email=pending_otp.email))

        if not user or not user.check_password(password):
            flash("Invalid credentials. Please verify your email/mobile and password.", "danger")
            return render_template('public/login.html', login_id=login_id)
            
        if not user.is_active:
            flash("Your account has been deactivated. Please contact municipal administration.", "danger")
            return render_template('public/login.html', login_id=login_id)

        if not getattr(user, 'is_email_verified', True) and is_smtp_configured():
            session['pending_otp_email'] = user.email
            session['pending_otp_name'] = user.full_name
            flash("Please verify your email address using the 6-digit OTP sent to your inbox before signing in.", "warning")
            return redirect(url_for('auth.verify_otp'))
            
        # Check if user is required to reset password on initial login
        if user.is_password_reset_required:
            from app.utils.translations import SUPPORTED_LANGUAGES
            saved_lang = session.get('lang') or request.cookies.get('sccmt_lang')
            session.clear()
            if saved_lang in SUPPORTED_LANGUAGES:
                session['lang'] = saved_lang
            session['force_reset_user_id'] = user.id
            session['force_reset_name'] = user.full_name
            session['force_reset_email'] = user.email
            session['force_reset_role'] = user.role
            flash("Welcome! Since this is your first login, please set a new password to activate your account.", "info")
            return redirect(url_for('auth.force_reset_password'))

        # Set session (always persistent so refreshes never unexpectedly log users out)
        from app.utils.translations import SUPPORTED_LANGUAGES
        pre_lang = session.get('lang') or request.cookies.get('sccmt_lang')
        pre_explicit = request.cookies.get('sccmt_lang_explicit') == '1'
        saved_user_lang = user.preferred_language if getattr(user, 'preferred_language', None) in SUPPORTED_LANGUAGES else None
        if saved_user_lang and saved_user_lang != 'en' and not (pre_explicit and pre_lang in SUPPORTED_LANGUAGES):
            active_lang = saved_user_lang
        elif pre_explicit and pre_lang in SUPPORTED_LANGUAGES:
            active_lang = pre_lang
            if user.preferred_language != active_lang:
                user.preferred_language = active_lang
        else:
            active_lang = saved_user_lang or (pre_lang if pre_lang in SUPPORTED_LANGUAGES else 'en')

        session.clear()
        session['user_id'] = user.id
        session['user_role'] = user.role
        session['user_name'] = user.full_name
        session['lang'] = active_lang
        session.permanent = True
        g.user = user
        g.active_lang = active_lang
        
        user.last_login_at = datetime.utcnow()
        db.session.commit()
        
        log_action(user.id, 'USER_LOGIN', 'user', user.id, details={'role': user.role, 'remember': remember})
        
        # Route to respective dashboard or safe relative next path
        role_dashboards = {
            'admin': 'admin.dashboard',
            'officer': 'officer.dashboard',
            'worker': 'worker.dashboard',
            'citizen': 'citizen.dashboard'
        }
        next_page = request.args.get('next', '').strip()
        if next_page and next_page.startswith('/') and not next_page.startswith('//'):
            resp = redirect(next_page)
        else:
            resp = redirect(url_for(role_dashboards.get(user.role, 'public.index')))
        resp.set_cookie('sccmt_lang', active_lang, max_age=31536000, path='/', samesite='Lax')
        resp.set_cookie('sccmt_lang_explicit', '0', max_age=31536000, path='/', samesite='Lax')
        return resp
        
    return render_template('public/login.html')

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(url_for('public.index'))
        
    if request.method == 'POST':
        is_ajax = _is_api_or_ajax()
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip()
        mobile = request.form.get('mobile', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        address = request.form.get('address', '').strip()
        city = request.form.get('city', '').strip()
        ward_number = request.form.get('ward_number', '').strip()
        
        form_data = {
            'full_name': full_name, 'email': email, 'mobile': mobile,
            'address': address, 'city': city, 'ward_number': ward_number
        }

        def _reg_error(err_msg, err_field=None, err_title='Registration Error'):
            if is_ajax:
                return jsonify({
                    'success': False,
                    'title': err_title,
                    'message': err_msg,
                    'field': err_field,
                }), 400
            if err_field not in ('email', 'mobile', 'both'):
                flash(err_msg, "danger")
            return render_template(
                'public/register.html',
                dup_popup_title=err_title if err_field in ('email', 'mobile', 'both') else None,
                dup_popup_message=err_msg if err_field in ('email', 'mobile', 'both') else None,
                dup_popup_field=err_field,
                **form_data,
            )
        
        # Validations
        if not full_name or len(full_name) < 2:
            return _reg_error("Please provide a valid full name.", "full_name")
            
        valid_email, email_res = validate_email(email)
        if not valid_email:
            return _reg_error(email_res, "email")
        email = email_res
        
        valid_mob, mob_res = validate_mobile_number(mobile)
        if not valid_mob:
            return _reg_error(mob_res, "mobile")
        mobile = mob_res
        
        if password != confirm_password:
            return _reg_error("Passwords do not match.", "confirm_password")
            
        valid_pw, pw_msg = validate_password_strength(password)
        if not valid_pw:
            return _reg_error(pw_msg, "password")
            
        # Uniqueness checks (normalized email & phone)
        dup_msg, dup_field, email, mobile = check_duplicate_user_contacts(email, mobile)
        if dup_msg:
            return _reg_error(dup_msg, dup_field, duplicate_title_for_field(dup_field))

        smtp_enabled = is_smtp_configured()
        if smtp_enabled:
            pending_data = {
                'full_name': full_name,
                'email': email,
                'mobile_number': mobile,
                'password_hash': generate_password_hash(password),
                'address': address if address else None,
                'city': city if city else 'City Centre',
                'ward_number': ward_number if ward_number else 'Ward 1',
                'preferred_language': getattr(g, 'active_lang', None) or session.get('lang') or 'en',
            }
            otp_ok, otp_msg, _wait = generate_and_send_otp(purpose='verify_email', pending_user_data=pending_data)
            if not otp_ok:
                err_msg = f"Unable to send verification OTP email right now ({otp_msg}). Your account was not created yet. Please try again."
                if is_ajax:
                    return jsonify({'success': False, 'message': err_msg, 'title': 'Verification Email Failed'}), 502
                flash(err_msg, "danger")
                return render_template('public/register.html')

            session['pending_otp_email'] = email
            session['pending_otp_name'] = full_name
            verify_target = url_for('auth.verify_otp', email=email)
            msg = "We sent a 6-digit verification OTP to your email address. Enter the OTP to create your account."
            if is_ajax:
                return jsonify({'success': True, 'message': msg, 'redirect': verify_target, 'redirect_url': verify_target}), 200
            flash(msg, "info")
            return redirect(verify_target)

        new_user = User(
            role='citizen',
            full_name=full_name,
            email=email,
            mobile_number=mobile,
            address=address if address else None,
            city=city if city else 'City Centre',
            ward_number=ward_number if ward_number else 'Ward 1',
            is_active=True,
            is_email_verified=True,
        )
        new_user.set_password(password)
        try:
            db.session.add(new_user)
            db.session.commit()
        except IntegrityError as exc:
            err_msg, err_field = resolve_duplicate_integrity_error(exc, email, mobile)
            return _reg_error(err_msg, err_field, duplicate_title_for_field(err_field))
        
        log_action(new_user.id, 'CITIZEN_REGISTER', 'user', new_user.id)

        msg = "Registration successful! You may now sign in with your credentials."
        if is_ajax:
            return jsonify({'success': True, 'message': msg, 'redirect_url': url_for('auth.login')}), 200
        flash(msg, "success")
        return redirect(url_for('auth.login'))
        
    return render_template('public/register.html')

@auth_bp.route('/logout')
def logout():
    from app.utils.translations import SUPPORTED_LANGUAGES
    user_id = session.get('user_id')
    saved_lang = session.get('lang') or request.cookies.get('sccmt_lang')
    if user_id:
        log_action(user_id, 'USER_LOGOUT', 'user', user_id)
    session.clear()
    if saved_lang in SUPPORTED_LANGUAGES:
        session['lang'] = saved_lang
        g.active_lang = saved_lang
    g.pop('user', None)
    flash("You have been signed out successfully.", "info")
    resp = redirect(url_for('public.index'))
    if saved_lang in SUPPORTED_LANGUAGES:
        resp.set_cookie('sccmt_lang', saved_lang, max_age=31536000, path='/', samesite='Lax')
        resp.set_cookie('sccmt_lang_explicit', '0', max_age=31536000, path='/', samesite='Lax')
    return resp

@auth_bp.route('/verify-otp', methods=['GET', 'POST'])
def verify_otp():
    is_ajax = _is_api_or_ajax()
    email = (request.values.get('email') or session.get('pending_otp_email') or '').strip().lower()
    if request.method == 'POST':
        otp_code = (request.form.get('otp') or '').strip()
        if not otp_code:
            otp_code = ''.join((request.form.get(f'otp_{i}') or '').strip() for i in range(6))

        if not email:
            msg = "Session expired. Please sign in or register again to verify your email."
            if is_ajax:
                return jsonify({'success': False, 'message': msg}), 400
            flash(msg, "warning")
            return redirect(url_for('auth.login'))

        ok, msg, verified_user = verify_otp_code(email, otp_code, purpose='verify_email')
        if ok:
            session.pop('pending_otp_email', None)
            session.pop('pending_otp_name', None)
            if verified_user:
                from app.models.audit import AuditLog
                has_reg_log = AuditLog.query.filter_by(
                    user_id=verified_user.id, action='CITIZEN_REGISTER'
                ).first()
                if not has_reg_log:
                    log_action(verified_user.id, 'CITIZEN_REGISTER', 'user', verified_user.id)
                log_action(verified_user.id, 'EMAIL_OTP_VERIFIED', 'user', verified_user.id)
                try:
                    send_account_verified_email(verified_user)
                except Exception:
                    pass
            next_url = url_for('auth.login')
            if is_ajax:
                return jsonify({'success': True, 'message': msg, 'redirect_url': next_url}), 200
            flash(msg, "success")
            return redirect(next_url)

        if is_ajax:
            return jsonify({'success': False, 'message': msg}), 400
        flash(msg, "danger")

    cooldown_secs = int(current_app.config.get('OTP_RESEND_COOLDOWN_SECONDS', 60))
    expiry_secs = int(current_app.config.get('OTP_EXPIRY_SECONDS', 600))
    cooldown_remaining = 0
    expiry_remaining = 0
    if email:
        latest = (
            OtpVerification.query.filter_by(email=email, purpose='verify_email', consumed_at=None)
            .order_by(OtpVerification.id.desc())
            .first()
        )
        now = datetime.utcnow()
        if latest:
            if latest.last_sent_at:
                cooldown_remaining = max(0, int(cooldown_secs - (now - latest.last_sent_at).total_seconds()))
            if latest.expires_at:
                expiry_remaining = max(0, int((latest.expires_at - now).total_seconds()))

    return render_template(
        'public/verify_otp.html',
        email=email,
        full_name=session.get('pending_otp_name', ''),
        cooldown_remaining=cooldown_remaining,
        expiry_remaining=expiry_remaining or expiry_secs,
        smtp_configured=is_smtp_configured(),
    )


@auth_bp.route('/resend-otp', methods=['POST'])
def resend_otp():
    email = (request.form.get('email') or (request.get_json(silent=True) or {}).get('email') or session.get('pending_otp_email') or '').strip().lower()
    if not email:
        return jsonify({'success': False, 'message': 'Email address is required to resend OTP.'}), 400
    if not is_smtp_configured():
        return jsonify({'success': False, 'message': 'SMTP email service is not configured. Contact administration.'}), 503

    user = User.query.filter_by(email=email, is_active=True).first()
    if user:
        if getattr(user, 'is_email_verified', True):
            return jsonify({'success': False, 'message': 'This email address is already verified. Please sign in.'}), 400
        session['pending_otp_email'] = user.email
        session['pending_otp_name'] = user.full_name
        ok, msg, wait_secs = generate_and_send_otp(user, purpose='verify_email', is_resend=True)
    else:
        pending_rec = (
            OtpVerification.query.filter(
                OtpVerification.email == email,
                OtpVerification.purpose == 'verify_email',
                OtpVerification.pending_payload.isnot(None),
            )
            .order_by(OtpVerification.id.desc())
            .first()
        )
        if not pending_rec:
            return jsonify({'success': False, 'message': 'No pending registration found for this email address. Please register again.'}), 404
        try:
            pending_data = json.loads(pending_rec.pending_payload)
        except Exception:
            pending_data = None
        if not pending_data:
            return jsonify({'success': False, 'message': 'Pending registration expired. Please register again.'}), 404
        session['pending_otp_email'] = email
        session['pending_otp_name'] = pending_data.get('full_name', '')
        ok, msg, wait_secs = generate_and_send_otp(purpose='verify_email', pending_user_data=pending_data, is_resend=True)
    if ok:
        return jsonify({
            'success': True,
            'message': msg,
            'cooldown': wait_secs,
            'expiry_seconds': int(current_app.config.get('OTP_EXPIRY_SECONDS', 600)),
        }), 200
    status_code = 429 if wait_secs > 0 else 503
    return jsonify({'success': False, 'message': msg, 'cooldown': wait_secs}), status_code


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        login_id = request.form.get('login_id', '').strip()
        if not login_id:
            flash("Please enter your registered email address or mobile number.", "danger")
            return render_template('public/forgot_password.html')

        if not is_smtp_configured():
            flash("Email delivery service is currently unavailable. Please try again later or contact administration.", "danger")
            return render_template('public/forgot_password.html', login_id=login_id), 503

        user = User.query.filter(
            (User.email == login_id.lower()) | (User.mobile_number == login_id)
        ).first()

        if user and user.is_active and user.email:
            raw_token, expiry_mins = create_password_reset_token(user)
            # Token is stored in this instance's DB: locally route reset link back to the local origin so it resolves cleanly
            if not current_app.config.get('IS_CLOUD') and (request.host or '').lower().startswith(('127.0.0.1', 'localhost')):
                reset_base = request.host_url.rstrip('/')
            else:
                reset_base = get_app_base_url()
            reset_url = f"{reset_base}{url_for('auth.reset_password', token=raw_token)}"
            ok, err = send_password_reset_email(user, reset_url, expiry_minutes=expiry_mins)
            if not ok:
                flash("Unable to send password reset email right now. Please try again shortly.", "danger")
                return render_template('public/forgot_password.html', login_id=login_id), 502
            log_action(user.id, 'PASSWORD_RESET_REQUESTED', 'user', user.id)

        flash("If an active account exists with the provided details, password reset instructions have been sent to your registered email.", "info")
        return redirect(url_for('auth.login'))
    return render_template('public/forgot_password.html')


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    token_row, err_msg = validate_password_reset_token(token)
    if not token_row:
        flash(err_msg or "Invalid or expired password reset link.", "danger")
        return redirect(url_for('auth.forgot_password'))

    user = User.query.get(token_row.user_id)
    if request.method == 'POST':
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not new_password or not confirm_password:
            flash("Please enter and confirm your new password.", "danger")
            return render_template('public/reset_password.html', token=token, user=user)

        if new_password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template('public/reset_password.html', token=token, user=user)

        valid_pw, pw_msg = validate_password_strength(new_password)
        if not valid_pw:
            flash(pw_msg, "danger")
            return render_template('public/reset_password.html', token=token, user=user)

        now = datetime.utcnow()
        user.set_password(new_password)
        user.is_password_reset_required = False
        user.password_changed_at = now
        token_row.used_at = now
        db.session.commit()

        log_action(user.id, 'PASSWORD_RESET_TOKEN', 'user', user.id, details={'role': user.role})
        try:
            send_password_changed_email(user, changed_at=now)
        except Exception:
            pass

        flash("Your password has been updated successfully. Please sign in with your new password.", "success")
        return redirect(url_for('auth.login'))

    return render_template('public/reset_password.html', token=token, user=user)

@auth_bp.route('/force-reset-password', methods=['GET', 'POST'])
def force_reset_password():
    user_id = session.get('force_reset_user_id')
    if not user_id:
        flash("Session expired or invalid access. Please sign in.", "warning")
        return redirect(url_for('auth.login'))
        
    user = User.query.get(user_id)
    if not user or not user.is_active:
        session.clear()
        flash("Invalid user account. Please contact municipal administration.", "danger")
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if not new_password or not confirm_password:
            flash("Please enter and confirm your new password.", "danger")
            return render_template('public/force_reset_password.html', user=user)
            
        if new_password != confirm_password:
            flash("New passwords do not match. Please re-enter.", "danger")
            return render_template('public/force_reset_password.html', user=user)
            
        if len(new_password) < 6:
            flash("New password must be at least 6 characters long.", "danger")
            return render_template('public/force_reset_password.html', user=user)
            
        # Update user password and clear reset flag
        user.set_password(new_password)
        user.is_password_reset_required = False
        user.password_changed_at = datetime.utcnow()
        user.last_login_at = datetime.utcnow()
        db.session.commit()

        log_action(user.id, 'PASSWORD_RESET_INITIAL', 'user', user.id, details={'role': user.role})
        try:
            send_password_changed_email(user, changed_at=user.password_changed_at)
        except Exception:
            pass
        
        # Log user in directly and route to their dashboard
        from app.utils.translations import SUPPORTED_LANGUAGES
        saved_lang = session.get('lang') or request.cookies.get('sccmt_lang')
        active_lang = user.preferred_language if getattr(user, 'preferred_language', None) in SUPPORTED_LANGUAGES and user.preferred_language != 'en' else (saved_lang if saved_lang in SUPPORTED_LANGUAGES else 'en')
        session.clear()
        session['user_id'] = user.id
        session['user_role'] = user.role
        session['user_name'] = user.full_name
        session['lang'] = active_lang
        g.active_lang = active_lang
        
        flash("Your password has been successfully updated! Welcome to your dashboard.", "success")
        
        role_dashboards = {
            'admin': 'admin.dashboard',
            'officer': 'officer.dashboard',
            'worker': 'worker.dashboard',
            'citizen': 'citizen.dashboard'
        }
        return redirect(url_for(role_dashboards.get(user.role, 'public.index')))
        
    return render_template('public/force_reset_password.html', user=user)

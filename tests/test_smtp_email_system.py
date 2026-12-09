"""
Comprehensive End-to-End Test Suite for SCF SMTP Email System,
OTP Verification, Password Reset, Complaint Lifecycle Emails,
Duplicate Prevention, XSS Escaping, and SMTP Failure Handling.
Uses a genuine local TCP SMTP server speaking RFC 5321 wire protocol.
"""
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
import io
import os
import re
import socket
import threading
import unittest

from app import create_app, db
from app.models.category import ComplaintCategory
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.email_log import EmailDeliveryLog, OtpVerification, PasswordResetToken
from app.models.user import User
from app.models.workflow import Worker
from app.services.complaint_service import (
    assign_complaint_to_worker,
    assign_department_officer,
    create_complaint,
    officer_verify_work,
    transition_complaint_status,
)
from app.services.email_service import generate_and_send_otp, verify_smtp_connection


class LocalCaptureSMTPServer:
    """Lightweight RFC 5321 localhost SMTP server capturing raw wire emails."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.messages = []
        self._stop = False
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        self.sock.settimeout(0.2)
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn):
        with conn:
            conn.settimeout(5)
            conn.sendall(b'220 localhost SCF Mock-Free Test SMTP Ready\r\n')
            buf = b''
            mail_from = None
            rcpt_to = []
            in_data = False
            data_lines = []
            while not self._stop:
                try:
                    chunk = conn.recv(4096)
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk
                while b'\n' in buf:
                    raw_line, buf = buf.split(b'\n', 1)
                    line = raw_line.rstrip(b'\r')
                    if in_data:
                        if line == b'.':
                            in_data = False
                            raw_bytes = b'\r\n'.join(data_lines)
                            parsed = BytesParser(policy=policy.default).parsebytes(raw_bytes)
                            self.messages.append({
                                'mail_from': mail_from,
                                'rcpt_to': list(rcpt_to),
                                'subject': parsed['Subject'],
                                'to': parsed['To'],
                                'from': parsed['From'],
                                'raw': raw_bytes,
                                'parsed': parsed,
                            })
                            data_lines = []
                            conn.sendall(b'250 2.0.0 OK queued\r\n')
                        else:
                            if line.startswith(b'..'):
                                line = line[1:]
                            data_lines.append(line)
                        continue

                    cmd = line.decode('utf-8', 'ignore').strip()
                    upper = cmd.upper()
                    if upper.startswith('EHLO') or upper.startswith('HELO'):
                        conn.sendall(b'250-localhost\r\n250 SIZE 10485760\r\n')
                    elif upper.startswith('MAIL FROM:'):
                        mail_from = cmd[10:].strip(' <>')
                        conn.sendall(b'250 2.1.0 Ok\r\n')
                    elif upper.startswith('RCPT TO:'):
                        rcpt_to.append(cmd[8:].strip(' <>'))
                        conn.sendall(b'250 2.1.5 Ok\r\n')
                    elif upper == 'DATA':
                        in_data = True
                        data_lines = []
                        conn.sendall(b'354 End data with <CR><LF>.<CR><LF>\r\n')
                    elif upper == 'NOOP':
                        conn.sendall(b'250 2.0.0 OK\r\n')
                    elif upper == 'RSET':
                        mail_from = None
                        rcpt_to = []
                        conn.sendall(b'250 2.0.0 Ok\r\n')
                    elif upper == 'QUIT':
                        conn.sendall(b'221 2.0.0 Bye\r\n')
                        return
                    else:
                        conn.sendall(b'250 OK\r\n')

    def stop(self):
        self._stop = True
        try:
            self.sock.close()
        except OSError:
            pass


class SmtpEmailSystemTestCase(unittest.TestCase):
    def setUp(self):
        self.smtp = LocalCaptureSMTPServer()
        self.app = create_app('testing')
        self.app.config.update(
            SMTP_HOST='127.0.0.1',
            SMTP_PORT=self.smtp.port,
            SMTP_USER='',
            SMTP_PASSWORD='',
            SMTP_FROM_EMAIL='noreply@scf.gov.in',
            SMTP_FROM_NAME='Smart Civic Flow',
            SMTP_SECURE='none',
            APP_BASE_URL='https://sccmt.vercel.app',
            OTP_EXPIRY_SECONDS=600,
            OTP_RESEND_COOLDOWN_SECONDS=60,
            PASSWORD_RESET_EXPIRY_SECONDS=1800,
        )
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.client = self.app.test_client()
        db.create_all()

        self.dept = Department(name='Water Supply', code='WTR-SMTP', is_active=True)
        db.session.add(self.dept)
        db.session.flush()
        self.cat = ComplaintCategory(
            name='Pipeline Leakage',
            department_id=self.dept.id,
            default_priority='high',
            sla_hours=48,
            is_active=True,
        )
        db.session.add(self.cat)
        db.session.flush()

        self.admin = User(role='admin', full_name='Admin SMTP', email='admin.smtp@test.gov', mobile_number='9890000001', is_active=True)
        self.admin.set_password('Admin@123')
        self.officer = User(role='officer', department_id=self.dept.id, full_name='Officer SMTP', email='officer.smtp@test.gov', mobile_number='9890000002', is_active=True)
        self.officer.set_password('Officer@123')
        self.worker_user = User(role='worker', department_id=self.dept.id, full_name='Worker SMTP', email='worker.smtp@test.gov', mobile_number='9890000003', is_active=True)
        self.worker_user.set_password('Worker@123')
        self.citizen = User(role='citizen', full_name='Citizen <script>alert(1)</script>', email='citizen.smtp@test.gov', mobile_number='9890000004', is_active=True)
        self.citizen.set_password('Citizen@123')

        db.session.add_all([self.admin, self.officer, self.worker_user, self.citizen])
        db.session.flush()
        db.session.add(Worker(user_id=self.worker_user.id, department_id=self.dept.id, employee_id='EMP-SMTP-01', is_available=True))
        db.session.commit()

    def tearDown(self):
        self.smtp.stop()
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _extract_bodies(self, msg_entry):
        parsed = msg_entry['parsed']
        # Every email must contain ZERO attachments and strictly alternative text/plain + text/html
        attachments = list(parsed.iter_attachments())
        self.assertEqual(len(attachments), 0, f"Unexpected email attachment(s) found in {msg_entry.get('subject')}")
        for part in parsed.walk():
            disp = str(part.get('Content-Disposition') or '')
            self.assertNotIn('attachment', disp.lower(), f"Attachment disposition in {msg_entry.get('subject')}")
            if part.get_content_maintype() != 'multipart':
                self.assertEqual(
                    str(part.get('Content-Transfer-Encoding') or '').lower(),
                    'quoted-printable',
                    f"Expected quoted-printable encoding instead of base64 in {msg_entry.get('subject')}",
                )
        html_part = parsed.get_body(preferencelist=('html',))
        text_part = parsed.get_body(preferencelist=('plain',))
        html_str = html_part.get_content() if html_part else ''
        text_str = text_part.get_content() if text_part else ''
        is_pw_reset = 'Password Reset Request' in (msg_entry.get('subject') or '')
        if html_str:
            self.assertIn('https://sccmt.vercel.app/static/img/scf-logo.png', html_str)
            self.assertIn('width="70" height="40"', html_str)
            if not is_pw_reset:
                self.assertNotIn('127.0.0.1', html_str)
                self.assertNotIn('http://localhost', html_str)
            self.assertNotIn('civic-desk@gov.portal', html_str)
            self.assertNotIn('1800-425-0000', html_str)
        if text_str:
            if not is_pw_reset:
                self.assertNotIn('http://localhost', text_str)
            self.assertNotIn('civic-desk@gov.portal', text_str)
            self.assertNotIn('1800-425-0000', text_str)
        return html_str, text_str

    def test_01_smtp_handshake_and_otp_registration_cooldown_expiry_replay(self):
        ok_conn, conn_msg = verify_smtp_connection()
        self.assertTrue(ok_conn, conn_msg)

        # 1. Citizen registers -> triggers real OTP email & defers User DB creation until OTP confirmed
        reg_res = self.client.post('/auth/register', data={
            'full_name': 'Priya Kumar',
            'email': 'priya.otp@test.gov',
            'mobile': '9890000099',
            'password': 'Password@123',
            'confirm_password': 'Password@123',
        }, headers={'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'})
        self.assertEqual(reg_res.status_code, 200)
        reg_data = reg_res.get_json()
        self.assertTrue(reg_data['success'])
        self.assertIn('/auth/verify-otp', reg_data['redirect_url'])

        # User must NOT exist in users table before OTP verification succeeds
        self.assertIsNone(User.query.filter_by(email='priya.otp@test.gov').first())

        # Verify real SMTP OTP message was delivered with RFC 5322 inbox headers and selectable copyable OTP
        otp_msgs = [m for m in self.smtp.messages if 'priya.otp@test.gov' in m['rcpt_to']]
        self.assertEqual(len(otp_msgs), 1)
        self.assertEqual(otp_msgs[0]['subject'], 'Your Verification Code – SCF')
        self.assertIsNotNone(otp_msgs[0]['parsed']['Message-ID'])
        self.assertIsNotNone(otp_msgs[0]['parsed']['Date'])
        self.assertIsNotNone(otp_msgs[0]['parsed']['Reply-To'])
        html_body, text_body = self._extract_bodies(otp_msgs[0])
        self.assertIn('Priya Kumar', html_body)
        self.assertIn('user-select:all', html_body)
        self.assertIn('Open SCF Verification Page', html_body)
        self.assertNotIn('civic-desk@gov.portal', html_body)
        self.assertNotIn('http://localhost', html_body)
        m_otp = re.search(r'\b(\d{6})\b', text_body)
        self.assertIsNotNone(m_otp)
        real_otp = m_otp.group(1)

        # Verify plaintext OTP is NOT stored in DB, pending_payload is present
        otp_row = OtpVerification.query.filter_by(email='priya.otp@test.gov').order_by(OtpVerification.id.desc()).first()
        self.assertIsNotNone(otp_row)
        self.assertIsNone(otp_row.user_id)
        self.assertIsNotNone(otp_row.pending_payload)
        self.assertNotIn(real_otp, otp_row.otp_hash)

        # 2. Resend OTP immediately -> blocked by 60s cooldown (429) for pending account too
        resend_early = self.client.post('/auth/resend-otp', json={'email': 'priya.otp@test.gov'})
        self.assertEqual(resend_early.status_code, 429)
        self.assertFalse(resend_early.get_json()['success'])

        # 3. Verify Enter-OTP page renders animated digit boxes WITHOUT Copy button in Enter-OTP section
        page_res = self.client.get('/auth/verify-otp')
        self.assertEqual(page_res.status_code, 200)
        page_html = page_res.get_data(as_text=True)
        self.assertNotIn('id="copyOtpBtn"', page_html)
        self.assertIn('data-otp-digit="0"', page_html)
        self.assertIn('data-otp-digit="5"', page_html)
        self.assertIn('id="resendOtpBtn"', page_html)

        # 4. Pending login redirects cleanly to /auth/verify-otp
        login_unverified = self.client.post('/auth/login', data={'login_id': 'priya.otp@test.gov', 'password': 'Password@123'}, follow_redirects=False)
        self.assertEqual(login_unverified.status_code, 302)
        self.assertIn('/auth/verify-otp', login_unverified.headers.get('Location', ''))

        # 5. Wrong OTP rejected cleanly and user still NOT in DB
        bad_ver = self.client.post('/auth/verify-otp', data={'email': 'priya.otp@test.gov', 'otp': '000000' if real_otp != '000000' else '111111'}, headers={'X-Requested-With': 'XMLHttpRequest'})
        self.assertEqual(bad_ver.status_code, 400)
        self.assertFalse(bad_ver.get_json()['success'])
        self.assertIsNone(User.query.filter_by(email='priya.otp@test.gov').first())

        # 6. Correct OTP creates account in DB, marks verified, sends Welcome email, and shows on Admin Dashboard
        good_ver = self.client.post('/auth/verify-otp', data={'email': 'priya.otp@test.gov', 'otp': real_otp}, headers={'X-Requested-With': 'XMLHttpRequest'})
        self.assertEqual(good_ver.status_code, 200)
        self.assertTrue(good_ver.get_json()['success'])

        verified_user = User.query.filter_by(email='priya.otp@test.gov').first()
        self.assertIsNotNone(verified_user)
        self.assertTrue(verified_user.is_email_verified)

        # Admin Dashboard shows newly verified citizen cleanly
        self.client.post('/auth/login', data={'login_id': 'admin.smtp@test.gov', 'password': 'Admin@123'})
        dash_res = self.client.get('/admin/dashboard')
        self.assertEqual(dash_res.status_code, 200)
        dash_html = dash_res.get_data(as_text=True)
        self.assertIn('recentCitizensCard', dash_html)
        self.assertIn('Priya Kumar', dash_html)
        self.assertIn('priya.otp@test.gov', dash_html)
        self.client.get('/auth/logout')

        # 7. Replay of same OTP is rejected
        replay_ver = self.client.post('/auth/verify-otp', data={'email': 'priya.otp@test.gov', 'otp': real_otp}, headers={'X-Requested-With': 'XMLHttpRequest'})
        self.assertEqual(replay_ver.status_code, 400)
        self.assertFalse(replay_ver.get_json()['success'])

        # 8. Resend OTP uses dedicated template & expired OTP is rejected
        user_obj = User.query.filter_by(email='priya.otp@test.gov').first()
        user_obj.is_email_verified = False
        db.session.commit()
        ok_s, _, _ = generate_and_send_otp(user_obj, purpose='verify_email', is_resend=True)
        self.assertTrue(ok_s)
        latest_otp_row = OtpVerification.query.filter_by(email='priya.otp@test.gov', consumed_at=None).order_by(OtpVerification.id.desc()).first()
        latest_otp_row.expires_at = datetime.utcnow() - timedelta(minutes=2)
        db.session.commit()
        latest_msg = [m for m in self.smtp.messages if 'priya.otp@test.gov' in m['rcpt_to'] and m['subject'] == 'Your New Verification Code – SCF'][-1]
        resend_html, txt2 = self._extract_bodies(latest_msg)
        self.assertIn('NEW VERIFICATION CODE', resend_html)
        exp_otp = re.search(r'\b(\d{6})\b', txt2).group(1)
        exp_res = self.client.post('/auth/verify-otp', data={'email': 'priya.otp@test.gov', 'otp': exp_otp}, headers={'X-Requested-With': 'XMLHttpRequest'})
        self.assertEqual(exp_res.status_code, 400)
        self.assertIn('expired', exp_res.get_json()['message'].lower())

    def test_02_password_reset_token_and_password_changed_confirmation(self):
        # 1. Request password reset via forgot-password
        fp_res = self.client.post('/auth/forgot-password', data={'login_id': 'citizen.smtp@test.gov'}, follow_redirects=True)
        self.assertEqual(fp_res.status_code, 200)

        reset_msgs = [m for m in self.smtp.messages if 'citizen.smtp@test.gov' in m['rcpt_to'] and 'Password Reset Request' in m['subject']]
        self.assertEqual(len(reset_msgs), 1)
        html_b, text_b = self._extract_bodies(reset_msgs[0])
        # XSS escaped in user name, password NOT present
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html_b)
        self.assertNotIn('<script>alert(1)</script>', html_b)
        self.assertNotIn('Citizen@123', html_b)
        self.assertNotIn('Citizen@123', text_b)

        m_tok = re.search(r'/auth/reset-password/([A-Za-z0-9_\-]+)', text_b)
        self.assertIsNotNone(m_tok)
        token = m_tok.group(1)

        # GET reset page directly returns 200 (never 404)
        get_rp = self.client.get(f'/auth/reset-password/{token}')
        self.assertEqual(get_rp.status_code, 200)
        self.assertIn(b'Set a New Password', get_rp.data)

        # 2. Submit new password using token
        rp_res = self.client.post(f'/auth/reset-password/{token}', data={
            'new_password': 'NewStrong@999',
            'confirm_password': 'NewStrong@999',
        }, follow_redirects=True)
        self.assertEqual(rp_res.status_code, 200)
        self.assertIn(b'updated successfully', rp_res.data)

        # Verify password changed email sent & never includes password
        pw_msgs = [m for m in self.smtp.messages if 'citizen.smtp@test.gov' in m['rcpt_to'] and 'Your SCF Password Has Been Updated' in m['subject']]
        self.assertEqual(len(pw_msgs), 1)
        pw_html, pw_text = self._extract_bodies(pw_msgs[0])
        self.assertNotIn('NewStrong@999', pw_html)
        self.assertNotIn('NewStrong@999', pw_text)

        # 3. Single-use token replay rejected
        replay_res = self.client.post(f'/auth/reset-password/{token}', data={
            'new_password': 'Another@123',
            'confirm_password': 'Another@123',
        }, follow_redirects=True)
        self.assertIn(b'already been used', replay_res.data)

    def test_03_full_complaint_lifecycle_emails_and_deduplication(self):
        # 1. Create complaint -> Citizen confirmation + Admin operational alert
        comp = create_complaint(
            citizen_id=self.citizen.id,
            title='Burst pipe <img src=x onerror=alert(1)>',
            description='Heavy water flooding on Main St.',
            category_id=self.cat.id,
            priority='urgent',
            address='45 Main St',
        )
        cit_reg = [m for m in self.smtp.messages if 'citizen.smtp@test.gov' in m['rcpt_to'] and 'Complaint Successfully Registered' in m['subject']]
        adm_new = [m for m in self.smtp.messages if 'admin.smtp@test.gov' in m['rcpt_to'] and comp.complaint_ref in m['subject']]
        self.assertEqual(len(cit_reg), 1)
        self.assertEqual(len(adm_new), 1)
        reg_html, _ = self._extract_bodies(cit_reg[0])
        self.assertIn(comp.complaint_ref, reg_html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', reg_html)
        self.assertNotIn('<img src=x onerror=alert(1)>', reg_html)

        # 2. Admin assigns department officer -> Citizen + Officer emails
        assign_department_officer(comp, self.dept.id, self.officer.id, self.admin, admin_remarks='Dispatch fast')
        off_assign_msgs = [m for m in self.smtp.messages if 'officer.smtp@test.gov' in m['rcpt_to'] and 'Complaint Assigned to You' in m['subject']]
        self.assertEqual(len(off_assign_msgs), 1)
        off_html, _ = self._extract_bodies(off_assign_msgs[0])
        self.assertIn('DEPARTMENT OFFICER DESK', off_html)
        self.assertTrue(any('citizen.smtp@test.gov' in m['rcpt_to'] and 'Your Complaint Has Been Assigned' in m['subject'] for m in self.smtp.messages))

        # 3. Officer assigns worker -> Citizen + Worker + Admin emails
        assign_complaint_to_worker(comp, self.worker_user.id, self.officer, instructions='Shut off valve first')
        wrk_msgs = [m for m in self.smtp.messages if 'worker.smtp@test.gov' in m['rcpt_to'] and 'New Field Task Assigned' in m['subject']]
        self.assertEqual(len(wrk_msgs), 1)
        wrk_html, _ = self._extract_bodies(wrk_msgs[0])
        self.assertIn('FIELD WORK ORDER', wrk_html)

        # 4. Worker submits work completion via route -> Officer & Admin & Citizen notified
        self.client.post('/auth/login', data={'login_id': 'worker.smtp@test.gov', 'password': 'Worker@123'})
        self.client.post(f'/worker/tasks/{comp.id}', data={'action': 'start_work', 'remarks': 'Started site work'})
        self.client.post(f'/worker/tasks/{comp.id}', data={
            'action': 'submit_completion',
            'remarks': 'Pipe welded and sealed',
            'after_image': (io.BytesIO(b'\x89PNG\r\n\x1a\n' + b'\x00' * 120), 'after.png'),
        }, content_type='multipart/form-data')
        self.assertTrue(any('officer.smtp@test.gov' in m['rcpt_to'] and 'Work Submitted for Verification' in m['subject'] for m in self.smtp.messages))
        self.assertTrue(any('citizen.smtp@test.gov' in m['rcpt_to'] and 'Your Complaint Status Has Been Updated' in m['subject'] for m in self.smtp.messages))

        # 5. Officer verifies & resolves -> Citizen resolved email with feedback link
        officer_verify_work(comp, self.officer, 'approve', remarks='Leak completely fixed')
        res_msgs = [m for m in self.smtp.messages if 'citizen.smtp@test.gov' in m['rcpt_to'] and 'Your Civic Complaint Has Been Resolved' in m['subject']]
        self.assertEqual(len(res_msgs), 1)
        res_html, _ = self._extract_bodies(res_msgs[0])
        self.assertIn('Reopen', res_html)

        # 6. Citizen reopens complaint -> Citizen reopened email + Officer reinspection alert
        transition_complaint_status(comp, 'Reopened', self.citizen, remarks='Minor seepage remains')
        self.assertTrue(any('citizen.smtp@test.gov' in m['rcpt_to'] and 'Your Complaint Has Been Reopened' in m['subject'] for m in self.smtp.messages))
        self.assertTrue(any('officer.smtp@test.gov' in m['rcpt_to'] and 'Complaint Reopened for Reinspection' in m['subject'] for m in self.smtp.messages))

        # Verify all sent emails recorded accurately in EmailDeliveryLog with zero failures
        # and every delivered message carries logo, zero attachments, and valid RFC 5322 headers
        for msg in self.smtp.messages:
            self._extract_bodies(msg)
        logs = EmailDeliveryLog.query.all()
        self.assertTrue(len(logs) >= 10)
        self.assertTrue(all(l.status == 'Sent' for l in logs))

    def test_04_smtp_failure_does_not_corrupt_complaint_and_never_fakes_success(self):
        # Point SMTP to an unreachable closed port
        self.app.config['SMTP_PORT'] = 1
        self.app.config['SMTP_TIMEOUT'] = 1

        # Forgot password must NOT claim success or return 200 redirect with sent confirmation when SMTP fails
        fp_fail = self.client.post('/auth/forgot-password', data={'login_id': 'citizen.smtp@test.gov'})
        self.assertEqual(fp_fail.status_code, 502)
        self.assertIn(b'Unable to send password reset email', fp_fail.data)

        # Complaint creation still succeeds cleanly even if SMTP fails, and log marks Failed cleanly
        comp = create_complaint(
            citizen_id=self.citizen.id,
            title='Streetlight outage on Oak Ave',
            description='Three streetlights out near school crossing.',
            category_id=self.cat.id,
            priority='medium',
        )
        self.assertIsNotNone(comp.id)
        failed_logs = EmailDeliveryLog.query.filter_by(complaint_id=comp.id, status='Failed').all()
        self.assertTrue(len(failed_logs) >= 1)

        # Admin email logs endpoint hides secrets/OTPs & enforces RBAC
        self.client.post('/auth/login', data={'login_id': 'admin.smtp@test.gov', 'password': 'Admin@123'})
        log_res = self.client.get('/api/email-logs')
        self.assertEqual(log_res.status_code, 200)
        log_json = log_res.get_json()
        self.assertTrue(log_json['success'])
        self.assertNotIn('SMTP_PASSWORD', log_res.get_data(as_text=True))

    def test_05_startup_smtp_verification_and_health_sanitization(self):
        from app.services.email_service import run_startup_smtp_verification

        # 1. Reachable local SMTP verifies cleanly on startup
        st_ok = run_startup_smtp_verification(self.app)
        self.assertTrue(st_ok['configured'])
        self.assertTrue(st_ok['connected'])

        for ep in ('/health', '/api/health'):
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 200)
            raw = res.get_data(as_text=True)
            payload = res.get_json()
            self.assertTrue(payload['smtp']['configured'])
            self.assertTrue(payload['smtp']['connected'])
            self.assertNotIn('noreply@scf.gov.in', raw)

        # 2. Failed/unreachable SMTP redacts secrets in status & logs and never exposes credentials
        self.app.config['SMTP_USER'] = 'secret-user@test.gov'
        self.app.config['SMTP_PASSWORD'] = 'super-secret-pass'
        self.app.config['SMTP_PORT'] = 1
        self.app.config['SMTP_TIMEOUT'] = 1
        st_fail = run_startup_smtp_verification(self.app)
        self.assertTrue(st_fail['configured'])
        self.assertFalse(st_fail['connected'])
        self.assertNotIn('super-secret-pass', st_fail['message'])
        self.assertNotIn('secret-user@test.gov', st_fail['message'])

    def test_06_admin_email_diagnostics_and_smtp_secure_false_starttls(self):
        from app.services.email_service import classify_smtp_error

        # Non-admin access is strictly rejected
        self.client.post('/auth/login', data={'login_id': 'citizen.smtp@test.gov', 'password': 'Citizen@123'})
        deny_res = self.client.post('/api/smtp-test-email', json={'recipient_email': 'citizen.smtp@test.gov'})
        self.assertIn(deny_res.status_code, (302, 401, 403))
        self.client.get('/auth/logout')

        # Error categorization checks
        self.assertEqual(classify_smtp_error('535 5.7.8 Username and Password not accepted'), 'Authentication Failed')
        self.assertEqual(classify_smtp_error('timed out'), 'Connection / Timeout Error')

        # Admin diagnostics view & official SCF sender identity test email
        self.app.config['SMTP_FROM_EMAIL'] = 'scf.support12@gmail.com'
        self.app.config['SMTP_FROM_NAME'] = 'SCF'
        self.app.config['SMTP_SECURE'] = 'false'

        self.client.post('/auth/login', data={'login_id': 'admin.smtp@test.gov', 'password': 'Admin@123'})
        settings_res = self.client.get('/admin/settings')
        self.assertEqual(settings_res.status_code, 200)
        settings_html = settings_res.get_data(as_text=True)
        self.assertIn('smtpDiagnosticsCard', settings_html)
        self.assertIn('SCF &lt;scf.support12@gmail.com&gt;', settings_html)

        verify_res = self.client.post('/api/smtp-verify')
        self.assertEqual(verify_res.status_code, 200)
        verify_json = verify_res.get_json()
        self.assertTrue(verify_json['success'])
        self.assertTrue(verify_json['diagnostics']['connected'])
        self.assertTrue(verify_json['diagnostics']['authenticated'])

        test_res = self.client.post('/api/smtp-test-email', json={'recipient_email': 'frankthink12@gmail.com'})
        self.assertEqual(test_res.status_code, 200)
        test_json = test_res.get_json()
        self.assertTrue(test_json['success'])
        self.assertIn('SMTP server accepted', test_json['message'])

        sent_msgs = [m for m in self.smtp.messages if 'frankthink12@gmail.com' in m['rcpt_to']]
        self.assertEqual(len(sent_msgs), 1)
        self.assertEqual(sent_msgs[0]['from'], 'SCF <scf.support12@gmail.com>')

        # Seed / placeholder domains must be skipped automatically when sending via live external SMTP
        from app.services.email_service import _is_non_routable_seed_recipient
        gmail_cfg = {'host': 'smtp.gmail.com'}
        self.assertTrue(_is_non_routable_seed_recipient('admin@civic.gov', gmail_cfg))
        self.assertTrue(_is_non_routable_seed_recipient('officer.water@civic.gov', gmail_cfg))
        self.assertFalse(_is_non_routable_seed_recipient('frankthink12@gmail.com', gmail_cfg))
        self.assertFalse(_is_non_routable_seed_recipient('admin@civic.gov', {'host': '127.0.0.1'}))


if __name__ == '__main__':
    unittest.main()

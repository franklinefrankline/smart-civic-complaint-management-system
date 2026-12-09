"""
Responsive, Gmail/Outlook-compatible HTML + plain-text email templates for
Smart Civic Flow (SCF). Every dynamic user value is strictly HTML-escaped.
"""
from datetime import datetime
from html import escape
from urllib.parse import quote_plus


def _public_asset_base(base_url: str) -> str:
    clean = (base_url or 'https://sccmt.vercel.app').strip().rstrip('/')
    low = clean.lower()
    if '127.0.0.1' in low or 'localhost' in low:
        return 'https://sccmt.vercel.app'
    return clean


def _esc(val, default=''):
    if val is None or str(val).strip() == '':
        return escape(str(default))
    return escape(str(val).strip())


def _fmt_dt(dt):
    if dt is None:
        dt = datetime.utcnow()
    if isinstance(dt, str):
        return _esc(dt)
    return dt.strftime('%d %b %Y, %I:%M %p UTC')


def _text_footer(base_url: str = '') -> str:
    asset_base = _public_asset_base(base_url)
    return (
        "\n--\n"
        "SCF - Smart Civic Flow\n"
        "Official Support: scf.support12@gmail.com\n"
        f"Portal: {asset_base}\n"
    )


def _wrap_email_shell(
    *,
    primary_color: str,
    accent_color: str,
    badge_text: str,
    header_title: str,
    header_subtitle: str,
    body_html: str,
    base_url: str,
    preheader: str = '',
) -> str:
    safe_base = (base_url or 'https://sccmt.vercel.app').rstrip('/')
    asset_base = _public_asset_base(safe_base)
    logo_url = f"{asset_base}/static/img/scf-logo.png"
    year = datetime.utcnow().year
    safe_preheader = _esc(preheader or header_title)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_esc(header_title)}</title>
  <style>
    @media only screen and (max-width: 620px) {{
      .scf-container {{ width: 100% !important; border-radius: 0 !important; }}
      .scf-pad {{ padding: 20px 16px !important; }}
      .scf-otp-code {{ font-size: 28px !important; letter-spacing: 6px !important; }}
      .scf-btn {{ display: block !important; width: 100% !important; box-sizing: border-box !important; text-align: center !important; }}
    }}
  </style>
</head>
<body style="margin:0;padding:0;background-color:#eef2f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;-webkit-font-smoothing:antialiased;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#eef2f7;padding:24px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" class="scf-container" width="600" cellspacing="0" cellpadding="0" border="0" style="width:600px;max-width:100%;background-color:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #cbd5e1;box-shadow:0 8px 24px rgba(15,23,42,0.08);">
          <!-- Top Accent Bar -->
          <tr>
            <td style="height:5px;background-color:{accent_color};font-size:0;line-height:0;">&nbsp;</td>
          </tr>
          <!-- Branded Header -->
          <tr>
            <td class="scf-pad" style="background-color:{primary_color};padding:24px 32px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                <tr>
                  <td valign="middle" style="width:88px;">
                    <div style="width:70px;background-color:#ffffff;padding:5px 8px;text-align:center;border-radius:8px;border:1px solid #cbd5e1;">
                      <img src="{_esc(logo_url)}" alt="SCF – Smart Civic Flow Logo" width="70" height="40" style="display:block;width:70px;height:40px;border:0;font-family:sans-serif;font-size:13px;font-weight:800;color:#0f172a;line-height:40px;text-align:center;">
                    </div>
                  </td>
                  <td valign="middle" style="padding-left:14px;">
                    <div style="font-size:11px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;color:#cbd5e1;">
                      SCF &bull; {_esc(badge_text)}
                    </div>
                    <div style="font-size:21px;font-weight:800;color:#ffffff;line-height:1.25;margin-top:3px;">
                      {_esc(header_title)}
                    </div>
                    <div style="font-size:13px;color:#cbd5e1;margin-top:3px;">
                      {_esc(header_subtitle)}
                    </div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <!-- Main Body -->
          <tr>
            <td class="scf-pad" style="padding:28px 32px;background-color:#ffffff;">
              {body_html}
            </td>
          </tr>
          <!-- Consistent Municipal Footer -->
          <tr>
            <td class="scf-pad" style="background-color:#f8fafc;border-top:1px solid #e2e8f0;padding:18px 32px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                <tr>
                  <td style="font-size:12px;color:#475569;line-height:1.6;">
                    <strong style="color:#0f172a;">SCF &mdash; Smart Civic Flow</strong><br>
                    Official Support Email: <a href="mailto:scf.support12@gmail.com" style="color:{accent_color};text-decoration:none;">scf.support12@gmail.com</a><br>
                    <a href="{_esc(asset_base)}" style="color:{accent_color};text-decoration:none;font-weight:600;">Portal Home</a>
                    &nbsp;&bull;&nbsp;
                    <a href="{_esc(asset_base)}/track" style="color:{accent_color};text-decoration:none;font-weight:600;">Track Complaint</a>
                  </td>
                </tr>
                <tr>
                  <td style="padding-top:8px;font-size:11px;color:#64748b;">
                    &copy; {year} SCF (Smart Civic Flow). Service notification for your registered account.
                  </td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def _info_row(label: str, value_html: str) -> str:
    return (
        f'<tr>'
        f'<td style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:12px;font-weight:700;color:#475569;width:38%;vertical-align:top;">{_esc(label)}</td>'
        f'<td style="padding:9px 12px;border-bottom:1px solid #e2e8f0;font-size:13px;color:#0f172a;vertical-align:top;">{value_html}</td>'
        f'</tr>'
    )


def _cta_button(url: str, label: str, bg_color: str) -> str:
    return (
        f'<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:22px 0 8px;">'
        f'<tr><td align="center" style="border-radius:8px;background-color:{bg_color};">'
        f'<a class="scf-btn" href="{_esc(url)}" target="_blank" '
        f'style="display:inline-block;padding:13px 26px;font-size:14px;font-weight:700;color:#ffffff;text-decoration:none;border-radius:8px;background-color:{bg_color};">'
        f'{_esc(label)} &rarr;</a>'
        f'</td></tr></table>'
    )


def render_otp_email(*, full_name: str, otp_code: str, expiry_minutes: int = 10, base_url: str = '', purpose: str = 'verify_email', recipient_email: str = ''):
    """Template A: Dedicated Registration OTP template with large selectable OTP & copy action UX."""
    subject = 'Your Verification Code – SCF'
    safe_name = _esc(full_name, 'Citizen')
    safe_otp = _esc(otp_code)
    clean_base = (base_url or 'https://sccmt.vercel.app').rstrip('/')
    verify_url = f"{clean_base}/auth/verify-otp"
    if recipient_email:
        verify_url = f"{verify_url}?email={quote_plus(recipient_email)}"

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.6;">Hello <strong>{safe_name}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        Thank you for registering with <strong>SCF (Smart Civic Flow)</strong>. Use the 6-digit verification code below to verify your email address and create your portal account.
      </p>

      <!-- Dedicated OTP Card with Direct Select-to-Copy UX -->
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border:1px solid #cbd5e1;border-radius:12px;margin:16px 0 20px;">
        <tr>
          <td align="center" style="padding:24px 16px;">
            <div style="font-size:12px;font-weight:700;letter-spacing:0.8px;text-transform:uppercase;color:#1e40af;margin-bottom:10px;">
              Your Verification Code
            </div>
            <div class="scf-otp-code" style="display:inline-block;background-color:#ffffff;border:2px solid #2563eb;border-radius:10px;padding:12px 26px;font-family:'Courier New',Courier,monospace;font-size:34px;font-weight:800;letter-spacing:8px;color:#0f172a;user-select:all;-webkit-user-select:all;-moz-user-select:all;">{safe_otp}</div>
            <div style="margin-top:12px;">
              <a href="{_esc(verify_url)}" target="_blank" style="display:inline-block;background-color:#eff6ff;border:1px solid #93c5fd;color:#1d4ed8;padding:7px 16px;border-radius:999px;font-size:12px;font-weight:700;text-decoration:none;">
                Open SCF Verification Page &rarr;
              </a>
            </div>
            <div style="font-size:11px;color:#64748b;margin-top:8px;">
              Select and copy the 6-digit code above, then enter it on SCF to complete verification.
            </div>
            <div style="font-size:12px;font-weight:600;color:#334155;margin-top:10px;">
              Expires in {int(expiry_minutes)} minutes
            </div>
          </td>
        </tr>
      </table>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border-left:4px solid #64748b;border-radius:6px;margin-top:16px;">
        <tr>
          <td style="padding:12px 14px;font-size:12px;color:#334155;line-height:1.55;">
            Do not share this verification code with anyone. SCF staff will never call or message asking for your code. If you did not initiate this registration, you can ignore this email.
          </td>
        </tr>
      </table>
    """

    html = _wrap_email_shell(
        primary_color='#0f172a',
        accent_color='#2563eb',
        badge_text='REGISTRATION VERIFICATION',
        header_title='Verify Your Email Address',
        header_subtitle='SCF Account Registration Security Code',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Your SCF verification code is {otp_code}. Valid for {expiry_minutes} minutes.',
    )
    text = (
        f"Hello {full_name or 'Citizen'},\n\n"
        f"Thank you for registering with SCF (Smart Civic Flow).\n"
        f"Your 6-digit verification code is: {otp_code}\n"
        f"This code expires in {expiry_minutes} minutes.\n\n"
        f"Enter your verification code on SCF:\n{verify_url}\n\n"
        f"Do not share this code with anyone. If you did not request this, you can safely ignore this message.\n"
        + _text_footer(base_url)
    )
    return subject, html, text


def render_resend_otp_email(*, full_name: str, otp_code: str, expiry_minutes: int = 10, base_url: str = '', recipient_email: str = ''):
    """Template A2: Dedicated Resend OTP template with teal/slate visual identity."""
    subject = 'Your New Verification Code – SCF'
    safe_name = _esc(full_name, 'Citizen')
    safe_otp = _esc(otp_code)
    clean_base = (base_url or 'https://sccmt.vercel.app').rstrip('/')
    verify_url = f"{clean_base}/auth/verify-otp"
    if recipient_email:
        verify_url = f"{verify_url}?email={quote_plus(recipient_email)}"

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;line-height:1.6;">Hello <strong>{safe_name}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        Here is your newly requested <strong>SCF (Smart Civic Flow)</strong> verification code. Any previous verification codes sent earlier have now been deactivated.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f0fdfa;border:1px solid #99f6e4;border-radius:12px;margin:16px 0 20px;">
        <tr>
          <td align="center" style="padding:24px 16px;">
            <div style="font-size:12px;font-weight:700;letter-spacing:0.8px;text-transform:uppercase;color:#0f766e;margin-bottom:10px;">
              Fresh Verification OTP
            </div>
            <div class="scf-otp-code" style="display:inline-block;background-color:#ffffff;border:2px solid #0d9488;border-radius:10px;padding:12px 26px;font-family:'Courier New',Courier,monospace;font-size:34px;font-weight:800;letter-spacing:8px;color:#0f172a;user-select:all;-webkit-user-select:all;-moz-user-select:all;">{safe_otp}</div>
            <div style="margin-top:12px;">
              <a href="{_esc(verify_url)}" target="_blank" style="display:inline-block;background-color:#ccfbf1;border:1px solid #5eead4;color:#0f766e;padding:7px 16px;border-radius:999px;font-size:12px;font-weight:700;text-decoration:none;">
                Open SCF Verification Page &rarr;
              </a>
            </div>
            <div style="font-size:11px;color:#64748b;margin-top:8px;">
              Select and copy the 6-digit code above, then enter it on SCF to complete verification.
            </div>
            <div style="font-size:12px;font-weight:600;color:#115e59;margin-top:10px;">
              Expires in {int(expiry_minutes)} minutes
            </div>
          </td>
        </tr>
      </table>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border-left:4px solid #0d9488;border-radius:6px;">
        <tr>
          <td style="padding:12px 14px;font-size:12px;color:#334155;line-height:1.55;">
            For your protection, never share this code with anyone.
          </td>
        </tr>
      </table>
    """

    html = _wrap_email_shell(
        primary_color='#134e4a',
        accent_color='#0d9488',
        badge_text='NEW VERIFICATION CODE',
        header_title='Fresh Verification Code Issued',
        header_subtitle='Previous OTPs Have Been Deactivated',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Your new SCF verification code is {otp_code}. Valid for {expiry_minutes} minutes.',
    )
    text = (
        f"Hello {full_name or 'Citizen'},\n\n"
        f"Here is your newly requested SCF verification code (previous codes are deactivated): {otp_code}\n"
        f"Expires in {expiry_minutes} minutes.\n\n"
        f"Enter your verification code on SCF:\n{verify_url}\n\n"
        f"Do not share this code with anyone.\n"
        + _text_footer(base_url)
    )
    return subject, html, text


def render_account_verified_email(*, full_name: str, email: str, base_url: str = ''):
    """Account confirmation sent once citizen email OTP verification completes."""
    subject = 'Email Verified – Welcome to Smart Civic Flow'
    safe_base = (base_url or 'https://sccmt.vercel.app').rstrip('/')
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{_esc(full_name, 'Citizen')}</strong>,</p>
      <p style="margin:0 0 16px;font-size:14px;color:#334155;line-height:1.65;">
        Your email address (<strong>{_esc(email)}</strong>) has been verified. Your Smart Civic Flow account is now active and ready to submit and track municipal grievances.
      </p>
      <div style="background-color:#ecfdf5;border:1px solid #a7f3d0;border-radius:10px;padding:16px;font-size:13px;color:#065f46;">
        <strong>Account Status:</strong> Verified &amp; Active &bull; Real-time email &amp; portal notifications enabled.
      </div>
      {_cta_button(f"{safe_base}/auth/login", 'Sign In to Citizen Portal', '#059669')}
    """
    html = _wrap_email_shell(
        primary_color='#064e3b',
        accent_color='#10b981',
        badge_text='ACCOUNT ACTIVATED',
        header_title='Email Verified Successfully',
        header_subtitle='Welcome to Smart Civic Flow',
        body_html=body_html,
        base_url=base_url,
        preheader='Your SCF email address is verified and your account is active.',
    )
    text = (
        f"Hello {full_name},\n\n"
        f"Your email ({email}) has been verified and your Smart Civic Flow account is now active.\n"
        f"Sign in here: {safe_base}/auth/login\n"
    )
    return subject, html, text


def render_password_reset_email(*, full_name: str, reset_url: str, expiry_minutes: int = 30, base_url: str = ''):
    """Template B: Secure Action Card for Password Reset (never includes password)."""
    subject = 'Password Reset Request – SCF'
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{_esc(full_name, 'User')}</strong>,</p>
      <p style="margin:0 0 16px;font-size:14px;color:#334155;line-height:1.65;">
        We received a request to reset the password for your Smart Civic Flow account. Click the secure button below to set a new password.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#eef2ff;border:1px solid #c7d2fe;border-radius:12px;margin:16px 0;">
        <tr>
          <td style="padding:20px;text-align:center;">
            <div style="font-size:12px;font-weight:700;color:#312e81;text-transform:uppercase;letter-spacing:0.8px;">
              Single-Use Secure Reset Link
            </div>
            {_cta_button(reset_url, 'Reset Password Now', '#3b82f6')}
            <div style="font-size:12px;color:#4338ca;margin-top:6px;">
              This reset link expires in <strong>{int(expiry_minutes)} minutes</strong>.
            </div>
          </td>
        </tr>
      </table>

      <p style="margin:14px 0 8px;font-size:12px;color:#475569;">
        If the button does not work, copy and paste this link into your browser:
      </p>
      <p style="margin:0 0 16px;font-size:12px;word-break:break-all;background-color:#f8fafc;padding:10px;border-radius:6px;border:1px solid #e2e8f0;color:#1e40af;">
        {_esc(reset_url)}
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border-left:4px solid #475569;border-radius:6px;">
        <tr>
          <td style="padding:12px 14px;font-size:12px;color:#334155;line-height:1.55;">
            If you did not request a password reset, you can safely ignore this message &mdash; your password remains unchanged.
          </td>
        </tr>
      </table>
    """
    html = _wrap_email_shell(
        primary_color='#1e1b4b',
        accent_color='#3b82f6',
        badge_text='ACCOUNT RECOVERY',
        header_title='Password Reset Request',
        header_subtitle='Secure Tokenized Credential Recovery',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Use your single-use SCF reset link within {expiry_minutes} minutes.',
    )
    text = (
        f"Hello {full_name or 'User'},\n\n"
        f"We received a request to reset your Smart Civic Flow password.\n"
        f"Open this link within {expiry_minutes} minutes to set a new password:\n{reset_url}\n\n"
        f"If you did not request this, ignore this email; your current password remains unchanged.\n"
        + _text_footer(base_url)
    )
    return subject, html, text


def render_password_changed_email(*, full_name: str, email: str, changed_at=None, base_url: str = ''):
    """Template C: Security Confirmation after password change (never includes password)."""
    subject = 'Your SCF Password Has Been Updated'
    ts = _fmt_dt(changed_at)
    safe_base = (base_url or 'https://sccmt.vercel.app').rstrip('/')
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{_esc(full_name, 'User')}</strong>,</p>
      <p style="margin:0 0 16px;font-size:14px;color:#334155;line-height:1.65;">
        This is a security confirmation that the password for your Smart Civic Flow account was successfully updated.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#ecfdf5;border:1px solid #a7f3d0;border-radius:10px;margin:14px 0;">
        {_info_row('Account Email', f'<strong>{_esc(email)}</strong>')}
        {_info_row('Changed At', _esc(ts))}
        {_info_row('Security Status', '<span style="color:#047857;font-weight:700;">Password Updated Successfully</span>')}
      </table>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#fef2f2;border-left:4px solid #dc2626;border-radius:6px;margin-top:18px;">
        <tr>
          <td style="padding:12px 14px;font-size:12px;color:#7f1d1d;line-height:1.55;">
            <strong>Security Alert:</strong> If you did NOT make this change, contact SCF Support immediately at <strong>scf.support12@gmail.com</strong> and reset your password right away.
          </td>
        </tr>
      </table>

      {_cta_button(f"{safe_base}/auth/login", 'Sign In to Your Account', '#10b981')}
    """
    html = _wrap_email_shell(
        primary_color='#0f172a',
        accent_color='#10b981',
        badge_text='SECURITY CONFIRMATION',
        header_title='Password Updated',
        header_subtitle='Account Credential Audit Notice',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Your SCF password was updated on {ts}.',
    )
    text = (
        f"Hello {full_name or 'User'},\n\n"
        f"Your Smart Civic Flow password for {email} was updated on {ts}.\n"
        f"If you did NOT authorize this change, contact scf.support12@gmail.com immediately.\n"
        + _text_footer(base_url)
    )
    return subject, html, text


def render_complaint_registered_email(
    *,
    citizen_name: str,
    complaint_ref: str,
    category_name: str,
    department_name: str,
    title: str,
    description: str,
    submitted_at,
    status: str,
    track_url: str,
    base_url: str = '',
):
    """Template D: Official Registration Receipt style."""
    subject = 'Complaint Successfully Registered – SCF'
    ts = _fmt_dt(submitted_at)
    desc_preview = (description or '').strip()
    if len(desc_preview) > 420:
        desc_preview = desc_preview[:417] + '...'

    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Dear <strong>{_esc(citizen_name, 'Citizen')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        Your civic grievance has been officially logged in the <strong>Smart Civic Flow</strong> registry. Keep your reference ticket below to monitor real-time resolution updates.
      </p>

      <!-- Official Registration Receipt Ticket -->
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#ecfeff;border:2px solid #0891b2;border-radius:12px;margin:12px 0 18px;">
        <tr>
          <td align="center" style="padding:18px 16px;">
            <div style="font-size:11px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;color:#155e75;">
              OFFICIAL COMPLAINT REFERENCE ID
            </div>
            <div style="font-family:'Courier New',Courier,monospace;font-size:24px;font-weight:800;color:#0f172a;margin-top:6px;letter-spacing:1px;">
              {_esc(complaint_ref)}
            </div>
          </td>
        </tr>
      </table>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">
        {_info_row('Subject', f'<strong>{_esc(title)}</strong>')}
        {_info_row('Category', _esc(category_name, 'General Civic'))}
        {_info_row('Department', _esc(department_name, 'Pending Routing'))}
        {_info_row('Submitted Date', _esc(ts))}
        {_info_row('Current Status', f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;background-color:#cffafe;color:#155e75;font-weight:700;font-size:12px;">{_esc(status)}</span>')}
        {_info_row('Description', _esc(desc_preview))}
      </table>

      {_cta_button(track_url, 'Track Complaint Progress', '#0891b2')}
    """
    html = _wrap_email_shell(
        primary_color='#0f172a',
        accent_color='#0891b2',
        badge_text='REGISTRATION RECEIPT',
        header_title='Complaint Registered Successfully',
        header_subtitle=f'Reference Ticket: {complaint_ref}',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Complaint {complaint_ref} registered under {department_name}.',
    )
    text = (
        f"Dear {citizen_name or 'Citizen'},\n\n"
        f"Your complaint has been registered.\n"
        f"Reference ID: {complaint_ref}\n"
        f"Subject: {title}\n"
        f"Category: {category_name}\n"
        f"Department: {department_name}\n"
        f"Submitted: {ts}\n"
        f"Status: {status}\n"
        f"Description: {desc_preview}\n\n"
        f"Track Complaint: {track_url}\n"
    )
    return subject, html, text


def render_complaint_assigned_email(
    *,
    citizen_name: str,
    complaint_ref: str,
    department_name: str,
    assignee_label: str,
    assigned_at,
    status: str,
    track_url: str,
    base_url: str = '',
):
    """Template E: Assignment notification."""
    subject = 'Your Complaint Has Been Assigned – SCF'
    ts = _fmt_dt(assigned_at)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Dear <strong>{_esc(citizen_name, 'Citizen')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        Your complaint <strong>{_esc(complaint_ref)}</strong> has been assigned for action. Below are the current assignment details:
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#eef2ff;border:1px solid #c7d2fe;border-radius:10px;">
        {_info_row('Complaint Reference ID', f'<strong style="font-family:monospace;font-size:14px;color:#3730a3;">{_esc(complaint_ref)}</strong>')}
        {_info_row('Assigned Department', f'<strong>{_esc(department_name)}</strong>')}
        {_info_row('Assigned Officer / Team', _esc(assignee_label))}
        {_info_row('Assignment Date', _esc(ts))}
        {_info_row('Current Status', f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;background-color:#e0e7ff;color:#3730a3;font-weight:700;font-size:12px;">{_esc(status)}</span>')}
      </table>

      {_cta_button(track_url, 'Track Complaint', '#4f46e5')}
    """
    html = _wrap_email_shell(
        primary_color='#172554',
        accent_color='#4f46e5',
        badge_text='ASSIGNMENT UPDATE',
        header_title='Complaint Assigned for Action',
        header_subtitle=f'Ticket {complaint_ref} • {department_name}',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Complaint {complaint_ref} assigned to {department_name}.',
    )
    text = (
        f"Dear {citizen_name or 'Citizen'},\n\n"
        f"Complaint {complaint_ref} has been assigned.\n"
        f"Department: {department_name}\n"
        f"Assigned Officer / Team: {assignee_label}\n"
        f"Assignment Date: {ts}\n"
        f"Current Status: {status}\n\n"
        f"Track Complaint: {track_url}\n"
    )
    return subject, html, text


def render_complaint_status_updated_email(
    *,
    citizen_name: str,
    complaint_ref: str,
    previous_status: str,
    new_status: str,
    remarks: str,
    updated_at,
    track_url: str,
    base_url: str = '',
):
    """Template F: Timeline-style status transition card."""
    subject = 'Your Complaint Status Has Been Updated'
    ts = _fmt_dt(updated_at)
    safe_remarks = _esc(remarks, 'No additional remarks recorded.')
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Dear <strong>{_esc(citizen_name, 'Citizen')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        There is a status update on your civic grievance <strong>{_esc(complaint_ref)}</strong>.
      </p>

      <!-- Timeline Transition Strip -->
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f0f9ff;border:1px solid #bae6fd;border-radius:12px;margin-bottom:18px;">
        <tr>
          <td style="padding:18px 16px;text-align:center;">
            <span style="display:inline-block;padding:6px 12px;border-radius:6px;background-color:#e2e8f0;color:#334155;font-size:12px;font-weight:700;">
              {_esc(previous_status or 'Submitted')}
            </span>
            <span style="display:inline-block;padding:0 10px;font-size:16px;font-weight:800;color:#0284c7;">&rarr;</span>
            <span style="display:inline-block;padding:6px 12px;border-radius:6px;background-color:#0284c7;color:#ffffff;font-size:12px;font-weight:700;">
              {_esc(new_status)}
            </span>
          </td>
        </tr>
      </table>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">
        {_info_row('Complaint Reference ID', f'<strong style="font-family:monospace;">{_esc(complaint_ref)}</strong>')}
        {_info_row('Previous Status', _esc(previous_status or 'Submitted'))}
        {_info_row('New Status', f'<strong style="color:#0369a1;">{_esc(new_status)}</strong>')}
        {_info_row('Officer Remarks', safe_remarks)}
        {_info_row('Updated Date & Time', _esc(ts))}
      </table>

      {_cta_button(track_url, 'Track Complaint', '#0284c7')}
    """
    html = _wrap_email_shell(
        primary_color='#1e293b',
        accent_color='#0284c7',
        badge_text='TIMELINE STATUS UPDATE',
        header_title='Complaint Status Updated',
        header_subtitle=f'{complaint_ref} is now {new_status}',
        body_html=body_html,
        base_url=base_url,
        preheader=f'{complaint_ref} moved from {previous_status} to {new_status}.',
    )
    text = (
        f"Dear {citizen_name or 'Citizen'},\n\n"
        f"Complaint {complaint_ref} status has been updated.\n"
        f"Previous Status: {previous_status or 'Submitted'}\n"
        f"New Status: {new_status}\n"
        f"Remarks: {remarks or 'No additional remarks recorded.'}\n"
        f"Updated: {ts}\n\n"
        f"Track Complaint: {track_url}\n"
    )
    return subject, html, text


def render_complaint_resolved_email(
    *,
    citizen_name: str,
    complaint_ref: str,
    title: str,
    department_name: str,
    completed_at,
    officer_remarks: str,
    feedback_url: str,
    track_url: str,
    base_url: str = '',
):
    """Template G: Resolution confirmation with rating link & 7-day reopen rules."""
    subject = 'Your Civic Complaint Has Been Resolved'
    ts = _fmt_dt(completed_at)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Dear <strong>{_esc(citizen_name, 'Citizen')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        Good news! Field repairs for your complaint <strong>{_esc(complaint_ref)}</strong> have been verified by the department authority and marked <strong>Resolved</strong>.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#ecfdf5;border:1px solid #a7f3d0;border-radius:10px;margin-bottom:16px;">
        {_info_row('Complaint Reference ID', f'<strong style="font-family:monospace;color:#065f46;">{_esc(complaint_ref)}</strong>')}
        {_info_row('Issue Summary', _esc(title))}
        {_info_row('Resolving Department', _esc(department_name))}
        {_info_row('Completion Date', _esc(ts))}
        {_info_row('Officer Remarks', _esc(officer_remarks, 'Verified and approved by department authority.'))}
      </table>

      {_cta_button(feedback_url or track_url, 'Rate Service & View Resolution', '#059669')}

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border-left:4px solid #059669;border-radius:6px;margin-top:14px;">
        <tr>
          <td style="padding:12px 14px;font-size:12px;color:#334155;line-height:1.55;">
            <strong>Need Further Work?</strong> If repairs are incomplete or unsatisfactory, you may <strong>Reopen this complaint within 7 days</strong> directly from your <a href="{_esc(track_url)}" style="color:#059669;font-weight:700;">Complaint Details page</a> by providing a brief reason for reinspection.
          </td>
        </tr>
      </table>
    """
    html = _wrap_email_shell(
        primary_color='#064e3b',
        accent_color='#059669',
        badge_text='RESOLUTION CONFIRMED',
        header_title='Civic Complaint Resolved',
        header_subtitle=f'Reference {complaint_ref} • Verified Closure',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Your complaint {complaint_ref} has been resolved. Share your feedback.',
    )
    text = (
        f"Dear {citizen_name or 'Citizen'},\n\n"
        f"Your complaint {complaint_ref} ('{title}') has been resolved and verified.\n"
        f"Department: {department_name}\n"
        f"Completion Date: {ts}\n"
        f"Officer Remarks: {officer_remarks or 'Verified and approved.'}\n\n"
        f"Rate Resolution / Feedback: {feedback_url or track_url}\n"
        f"Reopen Policy: If repairs are unsatisfactory, you can reopen within 7 days from your complaint details page.\n"
    )
    return subject, html, text


def render_complaint_reopened_email(
    *,
    recipient_name: str,
    complaint_ref: str,
    reopen_reason: str,
    department_name: str,
    updated_at,
    track_url: str,
    base_url: str = '',
):
    """Template H: Reinspection notification for citizen/officer."""
    subject = 'Your Complaint Has Been Reopened – SCF'
    ts = _fmt_dt(updated_at)
    body_html = f"""
      <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{_esc(recipient_name, 'Citizen')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.65;">
        Complaint <strong>{_esc(complaint_ref)}</strong> has been reopened for mandatory departmental reinspection and corrective follow-up.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#fffbeb;border:1px solid #fde68a;border-radius:10px;">
        {_info_row('Complaint Reference ID', f'<strong style="font-family:monospace;color:#92400e;">{_esc(complaint_ref)}</strong>')}
        {_info_row('Reopening Reason', _esc(reopen_reason))}
        {_info_row('Current Department', _esc(department_name, 'Assigned Municipal Division'))}
        {_info_row('Reinspection Stage', 'Department Officer Review & Field Re-dispatch')}
        {_info_row('Updated Date', _esc(ts))}
      </table>

      {_cta_button(track_url, 'View Reopened Ticket', '#d97706')}
    """
    html = _wrap_email_shell(
        primary_color='#451a03',
        accent_color='#d97706',
        badge_text='REINSPECTION NOTICE',
        header_title='Complaint Reopened',
        header_subtitle=f'Ticket {complaint_ref} Queued for Reinspection',
        body_html=body_html,
        base_url=base_url,
        preheader=f'Complaint {complaint_ref} has been reopened for reinspection.',
    )
    text = (
        f"Hello {recipient_name or 'Citizen'},\n\n"
        f"Complaint {complaint_ref} has been reopened for reinspection.\n"
        f"Reason: {reopen_reason}\n"
        f"Department: {department_name}\n"
        f"Updated: {ts}\n\n"
        f"Track Ticket: {track_url}\n"
    )
    return subject, html, text


def render_admin_notification_email(
    *,
    recipient_name: str,
    recipient_role: str,
    event_category: str,
    alert_title: str,
    alert_summary: str,
    complaint_ref: str = '',
    department_name: str = '',
    status: str = '',
    priority: str = '',
    actor_name: str = '',
    details_note: str = '',
    action_url: str = '',
    action_label: str = 'Open in Portal',
    event_time=None,
    base_url: str = '',
):
    """Template I: Role-tailored operational alerts for Admins, Officers, and Field Workers."""
    ts = _fmt_dt(event_time)
    cat = (event_category or 'status_changed').lower()
    if cat in ('escalation', 'rework_required'):
        primary = '#0f172a'
        accent = '#dc2626'
        badge = 'URGENT OPERATIONAL ALERT'
        pill_bg = '#fee2e2'
        pill_fg = '#991b1b'
    elif cat in ('work_completed', 'reopened'):
        primary = '#1e293b'
        accent = '#d97706'
        badge = 'ACTION REQUIRED'
        pill_bg = '#fef3c7'
        pill_fg = '#92400e'
    else:
        primary = '#0f172a'
        accent = '#2563eb'
        badge = 'OPERATIONAL DISPATCH'
        pill_bg = '#dbeafe'
        pill_fg = '#1e40af'

    subject = f"{alert_title}" if 'SCF' in (alert_title or '') else f"{alert_title} – SCF"

    rows = ''
    if complaint_ref:
        rows += _info_row('Complaint Reference ID', f'<strong style="font-family:monospace;">{_esc(complaint_ref)}</strong>')
    if department_name:
        rows += _info_row('Department', _esc(department_name))
    if priority:
        rows += _info_row('Priority', f'<span style="text-transform:uppercase;font-weight:700;">{_esc(priority)}</span>')
    if status:
        rows += _info_row('Status', f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;background-color:{pill_bg};color:{pill_fg};font-weight:700;font-size:12px;">{_esc(status)}</span>')
    if actor_name:
        rows += _info_row('Updated By', _esc(actor_name))
    if details_note:
        rows += _info_row('Operational Notes', _esc(details_note))
    rows += _info_row('Timestamp', _esc(ts))

    cta = _cta_button(action_url or (base_url or 'https://sccmt.vercel.app'), action_label, accent)

    body_html = f"""
      <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{_esc(recipient_name, 'Team Member')}</strong> ({_esc((recipient_role or 'staff').title())}),</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.6;">
        {_esc(alert_summary)}
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-left:4px solid {accent};border-radius:8px;">
        {rows}
      </table>

      {cta}
    """

    html = _wrap_email_shell(
        primary_color=primary,
        accent_color=accent,
        badge_text=badge,
        header_title=alert_title,
        header_subtitle=f'Smart Civic Flow • {(recipient_role or "Staff").title()} Dispatch',
        body_html=body_html,
        base_url=base_url,
        preheader=alert_summary,
    )
    text = (
        f"Hello {recipient_name or 'Team Member'} ({(recipient_role or 'Staff').title()}),\n\n"
        f"{alert_summary}\n\n"
        + (f"Complaint Ref: {complaint_ref}\n" if complaint_ref else '')
        + (f"Department: {department_name}\n" if department_name else '')
        + (f"Priority: {priority}\n" if priority else '')
        + (f"Status: {status}\n" if status else '')
        + (f"Updated By: {actor_name}\n" if actor_name else '')
        + (f"Notes: {details_note}\n" if details_note else '')
        + f"Time: {ts}\n\n"
        + f"Open in Portal: {action_url or base_url}\n"
    )
    return subject, html, text


def render_officer_notification_email(
    *,
    recipient_name: str,
    event_category: str,
    alert_title: str,
    alert_summary: str,
    complaint_ref: str = '',
    department_name: str = '',
    status: str = '',
    priority: str = '',
    actor_name: str = '',
    details_note: str = '',
    action_url: str = '',
    action_label: str = 'Open Department Queue',
    event_time=None,
    base_url: str = '',
):
    """Template J: Dedicated Department Officer Dispatch design (#172554 / #0284c7)."""
    ts = _fmt_dt(event_time)
    subject = f"{alert_title}" if 'SCF' in (alert_title or '') else f"{alert_title} – SCF"
    rows = ''
    if complaint_ref:
        rows += _info_row('Ticket Reference', f'<strong style="font-family:monospace;color:#0369a1;">{_esc(complaint_ref)}</strong>')
    if department_name:
        rows += _info_row('Department', _esc(department_name))
    if priority:
        rows += _info_row('Priority Level', f'<span style="text-transform:uppercase;font-weight:700;">{_esc(priority)}</span>')
    if status:
        rows += _info_row('Current Status', f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;background-color:#e0f2fe;color:#0369a1;font-weight:700;font-size:12px;">{_esc(status)}</span>')
    if actor_name:
        rows += _info_row('Action By', _esc(actor_name))
    if details_note:
        rows += _info_row('Officer Remarks / Notes', _esc(details_note))
    rows += _info_row('Logged At', _esc(ts))

    body_html = f"""
      <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{_esc(recipient_name, 'Department Officer')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.6;">
        {_esc(alert_summary)}
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f0f9ff;border:1px solid #bae6fd;border-left:4px solid #0284c7;border-radius:8px;">
        {rows}
      </table>
      {_cta_button(action_url or (base_url or 'https://sccmt.vercel.app'), action_label, '#0284c7')}
    """
    html = _wrap_email_shell(
        primary_color='#172554',
        accent_color='#0284c7',
        badge_text='DEPARTMENT OFFICER DESK',
        header_title=alert_title,
        header_subtitle='Department Command & Verification Dispatch',
        body_html=body_html,
        base_url=base_url,
        preheader=alert_summary,
    )
    text = (
        f"Hello {recipient_name or 'Department Officer'},\n\n"
        f"{alert_summary}\n\n"
        + (f"Ticket Ref: {complaint_ref}\n" if complaint_ref else '')
        + (f"Department: {department_name}\n" if department_name else '')
        + (f"Priority: {priority}\n" if priority else '')
        + (f"Status: {status}\n" if status else '')
        + (f"Notes: {details_note}\n" if details_note else '')
        + f"Time: {ts}\n\n"
        + f"Open Officer Queue: {action_url or base_url}\n"
    )
    return subject, html, text


def render_worker_notification_email(
    *,
    recipient_name: str,
    event_category: str,
    alert_title: str,
    alert_summary: str,
    complaint_ref: str = '',
    department_name: str = '',
    status: str = '',
    priority: str = '',
    actor_name: str = '',
    details_note: str = '',
    action_url: str = '',
    action_label: str = 'Open Field Task',
    event_time=None,
    base_url: str = '',
):
    """Template K: Dedicated Field Worker Work-Order design (#064e3b / #059669)."""
    ts = _fmt_dt(event_time)
    subject = f"{alert_title}" if 'SCF' in (alert_title or '') else f"{alert_title} – SCF"
    rows = ''
    if complaint_ref:
        rows += _info_row('Task Ticket ID', f'<strong style="font-family:monospace;color:#047857;">{_esc(complaint_ref)}</strong>')
    if department_name:
        rows += _info_row('Division', _esc(department_name))
    if priority:
        rows += _info_row('Urgency', f'<span style="text-transform:uppercase;font-weight:700;">{_esc(priority)}</span>')
    if status:
        rows += _info_row('Task Status', f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;background-color:#d1fae5;color:#065f46;font-weight:700;font-size:12px;">{_esc(status)}</span>')
    if actor_name:
        rows += _info_row('Dispatched By', _esc(actor_name))
    if details_note:
        rows += _info_row('Field Instructions', _esc(details_note))
    rows += _info_row('Dispatched At', _esc(ts))

    body_html = f"""
      <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{_esc(recipient_name, 'Field Technician')}</strong>,</p>
      <p style="margin:0 0 18px;font-size:14px;color:#334155;line-height:1.6;">
        {_esc(alert_summary)}
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#ecfdf5;border:1px solid #a7f3d0;border-left:4px solid #059669;border-radius:8px;">
        {rows}
      </table>
      {_cta_button(action_url or (base_url or 'https://sccmt.vercel.app'), action_label, '#059669')}
    """
    html = _wrap_email_shell(
        primary_color='#064e3b',
        accent_color='#059669',
        badge_text='FIELD WORK ORDER',
        header_title=alert_title,
        header_subtitle='SCF Municipal Field Operations',
        body_html=body_html,
        base_url=base_url,
        preheader=alert_summary,
    )
    text = (
        f"Hello {recipient_name or 'Field Technician'},\n\n"
        f"{alert_summary}\n\n"
        + (f"Task Ticket ID: {complaint_ref}\n" if complaint_ref else '')
        + (f"Division: {department_name}\n" if department_name else '')
        + (f"Priority: {priority}\n" if priority else '')
        + (f"Status: {status}\n" if status else '')
        + (f"Instructions: {details_note}\n" if details_note else '')
        + f"Time: {ts}\n\n"
        + f"Open Field Task: {action_url or base_url}\n"
    )
    return subject, html, text

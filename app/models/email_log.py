from datetime import datetime
from app import db


class OtpVerification(db.Model):
    __tablename__ = 'otp_verifications'
    __table_args__ = (
        db.Index('idx_otp_email_purpose', 'email', 'purpose'),
        db.Index('idx_otp_expires', 'expires_at'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    email = db.Column(db.String(191), nullable=False, index=True)
    purpose = db.Column(db.String(40), nullable=False, default='verify_email')
    otp_hash = db.Column(db.String(255), nullable=False)
    pending_payload = db.Column(db.Text, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=5)
    resend_count = db.Column(db.Integer, nullable=False, default=0)
    last_sent_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    consumed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class PasswordResetToken(db.Model):
    __tablename__ = 'password_reset_tokens'
    __table_args__ = (
        db.Index('idx_pw_reset_user', 'user_id'),
        db.Index('idx_pw_reset_expires', 'expires_at'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    token_hash = db.Column(db.String(128), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])


class EmailDeliveryLog(db.Model):
    __tablename__ = 'email_delivery_logs'
    __table_args__ = (
        db.Index('idx_email_log_status', 'status'),
        db.Index('idx_email_log_event', 'event_type'),
        db.Index('idx_email_log_dedupe', 'dedupe_key'),
    )

    id = db.Column(db.Integer, primary_key=True)
    recipient_email = db.Column(db.String(191), nullable=False, index=True)
    recipient_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey('complaints.id', ondelete='SET NULL'), nullable=True)
    event_type = db.Column(db.String(60), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='Pending')
    attempts = db.Column(db.Integer, nullable=False, default=0)
    error_message = db.Column(db.String(500), nullable=True)
    dedupe_key = db.Column(db.String(128), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    sent_at = db.Column(db.DateTime, nullable=True)

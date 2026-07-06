import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
import random
from dotenv import load_dotenv

load_dotenv()  

def send_otp_email(to_email: str, otp: str):
    sender_email = os.getenv("EMAIL_USER")
    sender_password = os.getenv("EMAIL_PASSWORD")

    if not sender_email or not sender_password:
        raise ValueError("EMAIL_USER or EMAIL_PASSWORD not set in .env")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Your BuddyUp Verification Code"
    msg["From"] = f"BuddyUp <{sender_email}>"
    msg["To"] = to_email

    body = f"""
<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background:#f4f4f8;font-family:Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f8;padding:2rem 0;">
    <tr><td align="center">
      <table width="520" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e5e5e8;">

        <tr><td style="background:#1a1a2e;padding:2rem;text-align:center;">
          <div style="display:inline-flex;align-items:center;gap:10px;">
            <div style="width:36px;height:36px;border-radius:50%;background:linear-gradient(135deg,#7F77DD,#D4537E);display:inline-flex;align-items:center;justify-content:center;">
              <span style="color:#fff;font-size:18px;">👥</span>
            </div>
            <span style="font-size:22px;font-weight:600;color:#ffffff;letter-spacing:1px;">BuddyUp</span>
          </div>
          <p style="color:#9090b0;font-size:13px;margin:8px 0 0;">Your verification code</p>
        </td></tr>

        <tr><td style="padding:2rem;text-align:center;">
          <p style="font-size:15px;color:#555;margin:0 0 1.5rem;">
            Use the code below to verify your identity.<br>Do not share this with anyone.
          </p>

          <div style="background:#f8f8fb;border:1px solid #e5e5e8;border-radius:12px;padding:1.5rem;display:inline-block;min-width:220px;margin-bottom:1.5rem;">
            <p style="font-size:11px;color:#999;margin:0 0 8px;letter-spacing:2px;text-transform:uppercase;">your otp</p>
            <p style="font-size:42px;font-weight:700;letter-spacing:12px;color:#1a1a2e;margin:0;font-family:monospace;">{otp}</p>
          </div>

          <br>
          <div style="display:inline-block;background:#fffbeb;border:1px solid #fbbf24;border-radius:8px;padding:6px 16px;">
            <span style="font-size:13px;color:#b45309;font-weight:500;">⏱ Expires in 5 minutes</span>
          </div>
        </td></tr>

        <tr><td style="padding:0 2rem 1.5rem;">
          <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:1rem;">
            <p style="font-size:13px;color:#166534;margin:0;">
              ✅ If you did not request this code, you can safely ignore this email. Your account is secure.
            </p>
          </div>
        </td></tr>

        <tr><td style="border-top:1px solid #e5e5e8;padding:1rem 2rem;">
          <table width="100%"><tr>
            <td style="font-size:12px;color:#999;">© 2026 BuddyUp</td>
            <td align="right"><a href="mailto:socialbuddyup@gmail.com" style="font-size:12px;color:#4f46e5;text-decoration:none;">Support</a></td>
          </tr></table>
        </td></tr>

      </table>
    </td></tr>
  </table>
</body>
</html>
    """

    msg.attach(MIMEText(body, "html"))

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, to_email, msg.as_string())

    print(f"✅ OTP sent to {to_email}")


def generate_otp() -> str:
    return str(random.randint(100000, 999999))
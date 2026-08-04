"""Gmail SMTP でメールを送る。

Google は通常のログインパスワードでの SMTP 認証を廃止しているので、
2段階認証を有効にしたうえで発行する「アプリパスワード」が必要。
  https://myaccount.google.com/apppasswords
"""

from __future__ import annotations

import logging
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr

from .render import RenderedEmail

log = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465  # SSL
FROM_NAME = "AI News Detector"


class MailConfigError(RuntimeError):
    """必要な環境変数が足りていない。"""


@dataclass
class MailSettings:
    address: str
    app_password: str
    recipients: list[str]

    @classmethod
    def from_env(cls) -> "MailSettings":
        address = os.environ.get("GMAIL_ADDRESS", "").strip()
        password = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
        # アプリパスワードは表示上4桁ずつ区切られるが、実際の値に空白は含まない
        password = password.replace(" ", "")
        raw_to = os.environ.get("MAIL_TO", "").strip() or address

        missing = [
            name
            for name, value in (("GMAIL_ADDRESS", address), ("GMAIL_APP_PASSWORD", password))
            if not value
        ]
        if missing:
            raise MailConfigError(
                "メール送信に必要な環境変数が設定されていません: "
                + ", ".join(missing)
                + "（GitHub の Settings > Secrets and variables > Actions で設定してください）"
            )

        recipients = [addr.strip() for addr in raw_to.split(",") if addr.strip()]
        if not recipients:
            raise MailConfigError("MAIL_TO に有効な宛先がありません")

        return cls(address=address, app_password=password, recipients=recipients)


def build_message(email: RenderedEmail, settings: MailSettings) -> EmailMessage:
    """テキストとHTMLの両方を持つ multipart/alternative を組み立てる。"""
    message = EmailMessage()
    message["Subject"] = email.subject
    message["From"] = formataddr((FROM_NAME, settings.address))
    message["To"] = ", ".join(settings.recipients)

    # 先に set_content したほうがフォールバック（テキスト）になる
    message.set_content(email.text)
    message.add_alternative(email.html, subtype="html")
    return message


def send(email: RenderedEmail, settings: MailSettings | None = None) -> None:
    settings = settings or MailSettings.from_env()
    message = build_message(email, settings)

    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.login(settings.address, settings.app_password)
        smtp.send_message(message)

    log.info("送信しました: %s -> %s", email.subject, ", ".join(settings.recipients))

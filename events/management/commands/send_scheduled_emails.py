import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from events.scheduled_mail import send_due_emails

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send the follow-up and reminder emails that are due."

    def add_arguments(self, parser):
        parser.add_argument(
            "--loop",
            type=int,
            metavar="SECONDS",
            help="Keep running and check again after this many seconds.",
        )

    def handle(self, *args, loop=None, **options):
        if not loop:
            self.stdout.write(str(send_due_emails()))
            return
        logger.info("Checking for scheduled emails every %s seconds", loop)
        while True:
            try:
                close_old_connections()
                sent = send_due_emails()
                if any(sent.values()):
                    logger.info("Sent scheduled emails: %s", sent)
            except Exception:
                logger.exception("Scheduled email run failed, will retry")
            time.sleep(loop)

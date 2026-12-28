"""Stores the user's daily target of the day (daily_targets.py) when they log in or do something in the workflow."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from core.models import LoginHistory

from . import daily_targets
from .models import WorkflowEvent


@receiver(post_save, sender=LoginHistory, dispatch_uid='daily_target_on_login')
def on_login(sender, instance, created, raw=False, **kwargs):
    if created and not raw and instance.user_id and instance.status == LoginHistory.STATUS_SUCCESS:
        daily_targets.record(instance.user, instance.login_at.date())


@receiver(post_save, sender=WorkflowEvent, dispatch_uid='daily_target_on_work')
def on_work(sender, instance, created, raw=False, **kwargs):
    if created and not raw and instance.actor_id:
        daily_targets.record(instance.actor, instance.at.date())

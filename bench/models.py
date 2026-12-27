from django.db import models


class Event(models.Model):
    created = models.DateTimeField()
    kind = models.CharField(max_length=20)
    payload = models.TextField()

    class Meta:
        indexes = [models.Index(fields=["created", "id"], name="event_created_id")]

    def __str__(self):
        return f"{self.kind} #{self.pk}"

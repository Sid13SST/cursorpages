from django.urls import path

from bench import views

urlpatterns = [
    path("events/", views.event_list, name="event-list"),
    path("events.json", views.event_list_json, name="event-list-json"),
]

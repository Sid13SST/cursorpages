import re

from django.test import TestCase

from bench.models import Event
from bench.views import PER_PAGE

from .test_paginator import create_events


class EventListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        create_events(PER_PAGE * 2 + 5, distinct=3)
        cls.expected = list(
            Event.objects.order_by("-created", "-id").values_list("pk", flat=True)
        )

    def test_two_html_pages(self):
        first = self.client.get("/events/")
        self.assertNotContains(first, 'rel="prev"')
        self.assertEqual(
            [event.pk for event in first.context["page"]], self.expected[:PER_PAGE]
        )

        [link] = re.findall(r'rel="next" href="([^"]+)"', first.text)
        second = self.client.get("/events/" + link)
        self.assertEqual(
            [event.pk for event in second.context["page"]],
            self.expected[PER_PAGE : PER_PAGE * 2],
        )
        self.assertContains(second, 'rel="next"')

        [link] = re.findall(r'rel="prev" href="([^"]+)"', second.text)
        back = self.client.get("/events/" + link)
        self.assertEqual(list(back.context["page"]), list(first.context["page"]))

    def test_two_json_pages(self):
        first = self.client.get("/events.json").json()
        self.assertIsNone(first["previous_cursor"])
        second = self.client.get("/events.json", {"after": first["next_cursor"]}).json()
        self.assertEqual(
            [event["id"] for event in first["results"] + second["results"]],
            self.expected[: PER_PAGE * 2],
        )
        back = self.client.get(
            "/events.json", {"before": second["previous_cursor"]}
        ).json()
        self.assertEqual(back["results"], first["results"])

    def test_invalid_cursor(self):
        for query in ({"after": "x"}, {"after": "x", "before": "y"}):
            with self.subTest(query):
                self.assertEqual(self.client.get("/events/", query).status_code, 404)
                response = self.client.get("/events.json", query)
                self.assertEqual(response.status_code, 400)

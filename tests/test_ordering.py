import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.db import models
from django.db.models import F
from django.test import SimpleTestCase
from django.test.utils import isolate_apps

from cursorpages import CursorPaginator, UnsupportedOrdering
from cursorpages.cursors import decode


@isolate_apps("bench")
class OrderingTests(SimpleTestCase):
    """Only builds paginators, so the models don't need tables."""

    def setUp(self):
        class Author(models.Model):
            name = models.CharField(max_length=20)

            class Meta:
                app_label = "bench"

        class Article(models.Model):
            author = models.ForeignKey(Author, models.CASCADE)
            title = models.CharField(max_length=20)
            slug = models.SlugField(unique=True)
            published = models.DateField(null=True)

            class Meta:
                app_label = "bench"
                ordering = ["-title"]

        self.author, self.article = Author, Article

    def ordering(self, queryset, **kwargs):
        return CursorPaginator(queryset, 10, **kwargs).ordering

    def test_sources_in_order_of_precedence(self):
        articles = self.article.objects.all()
        self.assertEqual(
            self.ordering(articles.order_by("title"), ordering="slug"), ("slug", "id")
        )
        self.assertEqual(self.ordering(articles.order_by("slug")), ("slug", "id"))
        self.assertEqual(self.ordering(articles), ("-title", "-id"))
        self.assertEqual(self.ordering(articles.order_by()), ("id",))
        self.assertEqual(self.ordering(self.author.objects.all()), ("id",))

    def test_reverse(self):
        articles = self.article.objects.all()
        self.assertEqual(self.ordering(articles.reverse()), ("title", "id"))
        self.assertEqual(
            self.ordering(articles.reverse(), ordering="slug"), ("slug", "id")
        )

    def test_tiebreaker(self):
        articles = self.article.objects.all()
        for ordering, tiebreaker, expected in [
            ("title", None, ("title", "id")),
            (("title", "-slug"), None, ("title", "-slug", "-id")),
            (("title", "-pk"), None, ("title", "-id")),
            (("id", "title"), None, ("id", "title")),
            ("-title", "slug", ("-title", "-slug")),
            ("-slug", "slug", ("-slug",)),
            ("author_id", None, ("author_id", "id")),
        ]:
            with self.subTest(ordering=ordering, tiebreaker=tiebreaker):
                self.assertEqual(
                    self.ordering(articles, ordering=ordering, tiebreaker=tiebreaker),
                    expected,
                )

    def test_composite_primary_key(self):
        class Seat(models.Model):
            pk = models.CompositePrimaryKey("room", "number")
            room = models.IntegerField()
            number = models.IntegerField()

            class Meta:
                app_label = "bench"

        self.assertEqual(self.ordering(Seat.objects.all()), ("room", "number"))
        self.assertEqual(
            self.ordering(Seat.objects.order_by("-number")), ("-number", "-room")
        )

    def test_rejected(self):
        for ordering in [
            "?",
            F("title"),
            F("title").desc(),
            "author__name",
            "author",
            "published",
            "missing",
        ]:
            articles = self.article.objects.all()
            with self.subTest(ordering), self.assertRaises(UnsupportedOrdering):
                self.ordering(articles, ordering=[ordering])

    def test_rejected_tiebreaker(self):
        for tiebreaker in ("title", "published", "missing"):
            with self.subTest(tiebreaker), self.assertRaises(UnsupportedOrdering):
                self.ordering(self.article.objects.all(), tiebreaker=tiebreaker)

    def test_values_round_trip(self):
        class Sample(models.Model):
            day = models.DateField()
            price = models.DecimalField(max_digits=8, decimal_places=3)
            ratio = models.FloatField()
            length = models.DurationField()
            active = models.BooleanField()
            token = models.UUIDField()

            class Meta:
                app_label = "bench"

        values = {
            "day": date(2026, 2, 28),
            "price": Decimal("10.250"),
            "ratio": 0.1 + 0.2,
            "length": timedelta(days=3, microseconds=7),
            "active": False,
            "token": uuid.UUID(int=5),
        }
        paginator = CursorPaginator(Sample.objects.all(), 1, ordering=list(values))
        cursor = paginator.cursor_for(Sample(pk=1, **values))
        self.assertEqual(decode(paginator.terms, cursor).values, (*values.values(), 1))

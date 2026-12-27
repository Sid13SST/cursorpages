from django.http import Http404, JsonResponse
from django.shortcuts import render

from cursorpages import CursorPaginator, InvalidCursor

from .models import Event

PER_PAGE = 20


def get_page(params):
    paginator = CursorPaginator(Event.objects.all(), PER_PAGE, ordering="-created")
    if "after" in params and "before" in params:
        raise InvalidCursor("Pass either after or before, not both.")
    return paginator.page(after=params.get("after"), before=params.get("before"))


def event_list(request):
    try:
        page = get_page(request.GET)
    except InvalidCursor as error:
        raise Http404(str(error)) from error
    return render(request, "bench/event_list.html", {"page": page})


def event_list_json(request):
    try:
        page = get_page(request.GET)
    except InvalidCursor as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse(
        {
            "results": [
                {"id": event.pk, "created": event.created, "kind": event.kind}
                for event in page
            ],
            "next_cursor": page.next_cursor,
            "previous_cursor": page.previous_cursor,
        }
    )

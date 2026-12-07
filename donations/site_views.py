"""Manage Sites: admins create, rename, deactivate and (if unused) delete sites."""

from django.contrib import messages
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.forms import SiteForm
from accounts.roles import admin_required

from .models import Site


@admin_required
def site_list(request):
    if request.method == "POST":
        form = SiteForm(request.POST)
        if form.is_valid():
            site = Site.objects.create(name=form.cleaned_data["name"])
            messages.success(request, f"Added {site.name}. Staff can pick it right away.")
            return redirect("site-list")
    else:
        form = SiteForm()
    sites = Site.objects.annotate(donation_count=Count("donations")).order_by("-is_active", "name")
    return render(request, "donations/manage_sites.html", {"form": form, "sites": sites})


@admin_required
def site_edit(request, pk):
    site = get_object_or_404(Site.objects.annotate(donation_count=Count("donations")), pk=pk)
    if request.method == "POST":
        form = SiteForm(request.POST, site=site)
        if form.is_valid():
            old = site.name
            site.name = form.cleaned_data["name"]
            site.save(update_fields=["name"])
            if old != site.name:
                messages.success(request, f"Renamed “{old}” to “{site.name}”.")
            return redirect("site-list")
    else:
        form = SiteForm(initial={"name": site.name}, site=site)
    return render(request, "donations/manage_site_edit.html", {"form": form, "site": site})


@admin_required
@require_POST
def site_toggle_active(request, pk):
    site = get_object_or_404(Site, pk=pk)
    site.is_active = not site.is_active
    site.save(update_fields=["is_active"])
    if site.is_active:
        messages.success(request, f"{site.name} is active again and shows up in the site list.")
    else:
        messages.success(request, f"{site.name} is inactive. Its donations are kept, but staff can't pick it for new ones.")
    return redirect("site-list")


@admin_required
@require_POST
def site_delete(request, pk):
    site = get_object_or_404(Site, pk=pk)
    try:
        site.delete()
    except ProtectedError:
        messages.error(
            request,
            f"{site.name} has donations recorded, so it can't be deleted. Make it inactive instead.",
        )
        return redirect("site-list")
    messages.success(request, f"Deleted {site.name}.")
    return redirect("site-list")

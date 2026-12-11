"""
URL configuration for donations project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path

from giving.views.donors import donor_detail, donor_edit, donor_list
from giving.views.paypal import paypal_import
from giving.views.qbo_donors import qbo_donors_import
from giving.views.reports import donation_report, monthly_donor_report

urlpatterns = [
    path("admin/", admin.site.urls),
    path("imports/paypal/", paypal_import, name="paypal-import"),
    path("imports/qbo-donors/", qbo_donors_import, name="qbo-donors-import"),
    path("donors/", donor_list, name="donor-list"),
    path("donors/<uuid:donor_id>/", donor_detail, name="donor-detail"),
    path("donors/<uuid:donor_id>/edit/", donor_edit, name="donor-edit"),
    path("reports/donations/", donation_report, name="donation-report"),
    path("reports/monthly-donors/", monthly_donor_report, name="monthly-donor-report"),
    path("", paypal_import, name="paypal-import"),
]

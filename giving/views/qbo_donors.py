from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from giving.exceptions.qbo_donors import QboDonorImportError
from giving.forms.qbo_donors import QboDonorsCSVUploadForm
from giving.services.qbo_donors import import_qbo_donor_csv


@staff_member_required(login_url="admin:login")
def qbo_donors_import(request):
    form = QboDonorsCSVUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        uploaded_file = form.cleaned_data["file"]
        try:
            result = import_qbo_donor_csv(uploaded_file.read())
        except QboDonorImportError as error:
            form.add_error("file", str(error))
        else:
            messages.success(
                request,
                f"Imported {result.imported} donation(s); updated {result.updated}",
            )
    return render(request, "qbo_donors_import.html", {"form": form})

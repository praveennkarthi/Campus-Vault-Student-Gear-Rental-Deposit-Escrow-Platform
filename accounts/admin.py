from django.contrib import admin

from .models import StudentProfile


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "college_id", "department", "graduation_year", "is_verified")
    list_filter = ("department", "is_verified", "graduation_year")
    search_fields = ("user__username", "user__email", "college_id")

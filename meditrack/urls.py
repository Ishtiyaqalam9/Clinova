from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('clinic.urls')),
]

# Protected media serving (staff-only). No public media listing.
from django.urls import re_path
from clinic.views import protected_media

urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', protected_media, name='protected_media'),
]

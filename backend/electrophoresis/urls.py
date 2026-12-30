from django.urls import path

from . import photos

urlpatterns = [
    path("<int:gel_id>/blocks/", photos.blocks, name="gel_blocks"),
    path("<int:gel_id>/photos/", photos.upload, name="gel_photo_upload"),
    path("photos/<int:photo_id>/", photos.download, name="gel_photo"),
]

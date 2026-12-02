from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny

from events import views_auth as auth
from events import views_catalog as catalog
from events import views_registrations as registrations
from events import views_tasks as tasks

api = [
    path("health/", catalog.HealthView.as_view(), name="health"),
    path("auth/csrf/", auth.CsrfView.as_view(), name="csrf"),
    path("auth/signup/", auth.SignupView.as_view(), name="signup"),
    path("auth/login/", auth.LoginView.as_view(), name="login"),
    path("auth/logout/", auth.LogoutView.as_view(), name="logout"),
    path("auth/me/", auth.MeView.as_view(), name="me"),
    path("auth/password-reset/", auth.ResetView.as_view(), name="password-reset"),
    path("auth/password-reset/confirm/", auth.ConfirmResetView.as_view(), name="password-reset-confirm"),
    path("events/", catalog.CatalogView.as_view(), name="catalog"),
    path("events/<int:pk>/", catalog.EventView.as_view(), name="event-detail"),
    path("events/<int:event_id>/register/", registrations.RegisterView.as_view(), name="register"),
    path("conditions/", catalog.ConditionListView.as_view(), name="conditions"),
    path("venues/", catalog.VenueListView.as_view(), name="venues"),
    path("venues/<int:pk>/", catalog.VenueView.as_view(), name="venue-detail"),
    path("venues/<int:pk>/plan/", catalog.PlanView.as_view(), name="venue-plan"),
    path("venues/<int:pk>/route/", catalog.RouteView.as_view(), name="route"),
    path("me/registrations/", registrations.MyRegistrationsView.as_view(), name="my-registrations"),
    path("me/registrations/<int:pk>/", registrations.MyRegistrationView.as_view(), name="my-registration"),
    path("me/registrations/<int:pk>/cancel/", registrations.CancelRegistrationView.as_view(), name="cancel"),
    path("me/requests/", registrations.MyRequestsView.as_view(), name="my-requests"),
    path("me/requests/<int:pk>/", registrations.MyRequestView.as_view(), name="my-request"),
    path("organizer/events/", catalog.OrganizerEventsView.as_view(), name="organizer-events"),
    path("organizer/events/<int:pk>/", catalog.OrganizerEventView.as_view(), name="organizer-event"),
    path("organizer/events/<int:event_id>/registrations/", registrations.OrganizerRegistrationListView.as_view(),
         name="organizer-registrations"),
    path("organizer/registrations/<int:pk>/", registrations.OrganizerRegistrationView.as_view(),
         name="organizer-registration"),
    path("organizer/registrations/<int:pk>/cancel/", registrations.OrganizerCancelRegistrationView.as_view(),
         name="organizer-cancel"),
    path("organizer/events/<int:event_id>/requests/", registrations.OrganizerRequestsView.as_view(),
         name="organizer-requests"),
    path("organizer/requests/<int:pk>/", registrations.OrganizerRequestView.as_view(), name="organizer-request"),
    path("organizer/requests/<int:request_id>/tasks/", tasks.RequestTasksView.as_view(), name="request-tasks"),
    path("organizer/volunteers/", tasks.VolunteersView.as_view(), name="volunteers"),
    path("organizer/tasks/<int:pk>/", tasks.OrganizerTaskView.as_view(), name="organizer-task"),
    path("volunteer/tasks/", tasks.MyTasksView.as_view(), name="my-tasks"),
    path("volunteer/tasks/<int:pk>/", tasks.MyTaskView.as_view(), name="my-task"),
    path("volunteer/tasks/<int:pk>/complete/", tasks.CompleteTaskView.as_view(), name="complete-task"),
    path("venue-manager/venues/", catalog.ManagedVenuesView.as_view(), name="managed-venues"),
    path("venue-manager/venues/<int:pk>/", catalog.ManagedVenueView.as_view(), name="managed-venue"),
    path("venue-manager/venues/<int:pk>/plan/", catalog.ReplacePlanView.as_view(), name="replace-plan"),
    path("openapi/", SpectacularAPIView.as_view(authentication_classes=[], permission_classes=[AllowAny]),
         name="openapi"),
    path("docs/", SpectacularSwaggerView.as_view(
        url_name="openapi", authentication_classes=[], permission_classes=[AllowAny],
    ), name="api-docs"),
]

urlpatterns = [path("admin/", admin.site.urls), path("api/v1/", include(api))]
handler400 = "events.api_errors.bad_request"
handler404 = "events.api_errors.not_found"
handler500 = "events.api_errors.server_error"

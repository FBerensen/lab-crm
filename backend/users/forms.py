from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm, UserCreationForm

from .models import Laboratory


def laboratory_field(*, public=False):
    choices = Laboratory.objects.all()
    if public:
        choices = choices.filter(registration_open=True)
    return forms.ModelChoiceField(
        queryset=choices, label="Лаборатория", empty_label=None if public else "Выберите лабораторию",
        widget=forms.RadioSelect if public else forms.Select,
        error_messages={
            "required": "Выберите лабораторию.",
            "invalid_choice": "Эта лаборатория недоступна. Выберите другую из списка.",
        },
    )


class RegistrationForm(UserCreationForm):
    first_name = forms.CharField(label="Имя", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "given-name"}))
    last_name = forms.CharField(label="Фамилия", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "family-name"}))
    laboratory = laboratory_field(public=True)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("first_name", "last_name", "laboratory", "username")
        labels = {"username": "Логин"}
        help_texts = {"username": ""}


class StaffCreationForm(AdminUserCreationForm):
    laboratory = laboratory_field()


class StaffChangeForm(UserChangeForm):
    laboratory = laboratory_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        membership = getattr(self.instance, "lab_membership", None)
        if membership:
            self.initial["laboratory"] = membership.laboratory_id
            if membership.pending:
                self.fields["laboratory"].help_text = (
                    "Заявка на регистрацию. Проверьте лабораторию, назначьте доступ и отметьте «Активный»."
                )
        else:
            # Старые учётные записи можно редактировать до распределения по лабораториям.
            self.fields["laboratory"].required = False

    def clean(self):
        data = super().clean()
        membership = getattr(self.instance, "lab_membership", None)
        if membership and membership.pending and data.get("is_active") and not data.get("is_staff"):
            groups = data.get("groups")
            if groups is None or not groups.filter(name="Наццентр").exists():
                self.add_error("groups", "Для доступа только к журналу добавьте пользователя в группу «Наццентр».")
        return data

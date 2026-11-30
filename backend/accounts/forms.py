from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError

from .models import UserProfile
from academics.models import Department, Programme

User = get_user_model()


class AdminCreateAccountForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        required=False,
        label="Administrator username",
        help_text="Administrators use a designated username and a generated one-time password.",
        widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "e.g. system.admin"}),
    )
    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, label="Last name")
    email = forms.EmailField(label="Email address")
    role = forms.ChoiceField(
        choices=[
            (UserProfile.ROLE_STUDENT, "Student"),
            (UserProfile.ROLE_LECTURER, "Lecturer"),
            (UserProfile.ROLE_ADMIN, "System administrator"),
        ],
        label="Account role",
        help_text="System administrator accounts have full access to institutional settings and records.",
    )
    institutional_id = forms.CharField(
        max_length=60,
        required=False,
        label="Registration number / staff number",
        help_text=(
            "For students, enter the registration number. For lecturers, enter the staff number. "
            "It becomes the username and initial password."
        ),
    )
    phone_number = forms.CharField(max_length=30, required=False, label="Phone number")
    department = forms.ModelChoiceField(
        queryset=Department.objects.none(), required=False, label="Department",
        help_text="Required for lecturer accounts once departments have been configured.",
    )
    programme = forms.ModelChoiceField(
        queryset=Programme.objects.none(), required=False, label="Programme",
        help_text="Required for student accounts once programmes have been configured.",
    )
    current_level = forms.ChoiceField(
        choices=[("", "Select level")] + UserProfile.LEVEL_CHOICES,
        required=False, label="Current level",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(
            is_active=True,
            faculty__is_active=True,
        ).select_related("faculty").order_by("name")
        self.fields["programme"].queryset = Programme.objects.filter(
            is_active=True,
            department__is_active=True,
            department__faculty__is_active=True,
        ).select_related("department").order_by("name")

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        department = cleaned.get("department")
        programme = cleaned.get("programme")
        institutional_id = (cleaned.get("institutional_id") or "").strip()

        if role in {UserProfile.ROLE_STUDENT, UserProfile.ROLE_LECTURER}:
            if not institutional_id:
                label = "registration number" if role == UserProfile.ROLE_STUDENT else "staff number"
                account_holder = "student" if role == UserProfile.ROLE_STUDENT else "lecturer"
                self.add_error(
                    "institutional_id",
                    f"Enter the {account_holder}'s {label}.",
                )
            else:
                cleaned["institutional_id"] = institutional_id
                cleaned["username"] = institutional_id
                if User.objects.filter(username__iexact=institutional_id).exists():
                    self.add_error(
                        "institutional_id",
                        "An account already uses this registration or staff number.",
                    )
                elif UserProfile.objects.filter(
                    role__in=[UserProfile.ROLE_STUDENT, UserProfile.ROLE_LECTURER],
                    institutional_id__iexact=institutional_id,
                ).exists():
                    self.add_error(
                        "institutional_id",
                        "This institutional number is already assigned to an account of this type.",
                    )

        elif role == UserProfile.ROLE_ADMIN:
            username = (cleaned.get("username") or "").strip()
            if not username:
                self.add_error("username", "Enter a username for the administrator account.")
            elif User.objects.filter(username__iexact=username).exists():
                self.add_error("username", "This username is already in use.")
            else:
                cleaned["username"] = username
            cleaned["institutional_id"] = ""
            if department:
                self.add_error("department", "Administrator accounts are not assigned to an academic department.")
            if programme:
                self.add_error("programme", "Administrator accounts are not assigned to a student programme.")
            if cleaned.get("current_level"):
                self.add_error("current_level", "Current level applies to student accounts only.")

        if role == UserProfile.ROLE_STUDENT:
            if Programme.objects.filter(
                is_active=True,
                department__is_active=True,
                department__faculty__is_active=True,
            ).exists() and not programme:
                self.add_error("programme", "Select the student's programme.")
            if department:
                self.add_error("department", "Student academic assignment is determined by the selected programme.")
        elif role == UserProfile.ROLE_LECTURER:
            if Department.objects.filter(is_active=True, faculty__is_active=True).exists() and not department:
                self.add_error("department", "Select the lecturer's department.")
            if programme:
                self.add_error("programme", "Lecturer accounts are assigned to a department, not a student programme.")
            if cleaned.get("current_level"):
                self.add_error("current_level", "Current level applies to student accounts only.")

        return cleaned

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email


class AdminUpdateAccountForm(forms.Form):
    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, label="Last name")
    email = forms.EmailField(label="Email address")
    institutional_id = forms.CharField(
        max_length=60,
        required=False,
        label="Institutional ID",
        help_text="Changing this value also changes the username. The existing password is retained.",
    )
    phone_number = forms.CharField(max_length=30, required=False, label="Phone number")
    department = forms.ModelChoiceField(
        queryset=Department.objects.none(), required=False, label="Department",
        help_text="Required for lecturer accounts once departments have been configured.",
    )
    programme = forms.ModelChoiceField(
        queryset=Programme.objects.none(), required=False, label="Programme",
        help_text="Required for student accounts once programmes have been configured.",
    )
    current_level = forms.ChoiceField(
        choices=[("", "Select level")] + UserProfile.LEVEL_CHOICES,
        required=False, label="Current level",
    )

    def __init__(self, *args, user, **kwargs):
        self.user = user
        self.profile = user.profile
        initial = kwargs.pop("initial", {})
        initial.update({
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "institutional_id": self.profile.institutional_id,
            "phone_number": self.profile.phone_number,
            "department": self.profile.department_id,
            "programme": self.profile.programme_id,
            "current_level": self.profile.current_level,
        })
        kwargs["initial"] = initial
        super().__init__(*args, **kwargs)
        # Older accounts may predate mandatory email collection. Keep their
        # existing blank email valid during unrelated partial updates, while
        # continuing to require an email for accounts that already have one.
        self.fields["email"].required = bool(user.email)
        self.fields["department"].queryset = Department.objects.filter(
            is_active=True, faculty__is_active=True
        ).select_related("faculty").order_by("name")
        self.fields["programme"].queryset = Programme.objects.filter(
            is_active=True, department__is_active=True, department__faculty__is_active=True
        ).select_related("department").order_by("name")
        if self.profile.role == UserProfile.ROLE_STUDENT:
            self.fields["department"].disabled = True
        elif self.profile.role == UserProfile.ROLE_LECTURER:
            self.fields["programme"].disabled = True
            self.fields["current_level"].disabled = True

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        institutional_id = (cleaned.get("institutional_id") or "").strip()
        if self.profile.role in {UserProfile.ROLE_STUDENT, UserProfile.ROLE_LECTURER}:
            if self.profile.institutional_id and not institutional_id:
                self.add_error("institutional_id", "An existing registration or staff number cannot be cleared.")
            elif institutional_id and institutional_id != self.profile.institutional_id:
                if User.objects.filter(username__iexact=institutional_id).exclude(pk=self.user.pk).exists():
                    self.add_error("institutional_id", "An account already uses this registration or staff number.")
                elif UserProfile.objects.filter(
                    role__in=[UserProfile.ROLE_STUDENT, UserProfile.ROLE_LECTURER],
                    institutional_id__iexact=institutional_id,
                ).exclude(pk=self.profile.pk).exists():
                    self.add_error(
                        "institutional_id",
                        "This institutional number is already assigned to another account.",
                    )
                else:
                    cleaned["institutional_id"] = institutional_id
                    cleaned["username"] = institutional_id
            else:
                cleaned["institutional_id"] = institutional_id

        if self.profile.role == UserProfile.ROLE_STUDENT:
            if Programme.objects.filter(is_active=True, department__is_active=True, department__faculty__is_active=True).exists() and not cleaned.get("programme"):
                self.add_error("programme", "Select the student's programme.")
        elif self.profile.role == UserProfile.ROLE_LECTURER:
            if Department.objects.filter(is_active=True, faculty__is_active=True).exists() and not cleaned.get("department"):
                self.add_error("department", "Select the lecturer's department.")
            if cleaned.get("programme"):
                self.add_error("programme", "Lecturer accounts are assigned to a department, not a student programme.")
            if cleaned.get("current_level"):
                self.add_error("current_level", "Current level applies to student accounts only.")
        return cleaned


class InitialAdminSetupForm(forms.Form):
    bootstrap_token = forms.CharField(
        label="One-time setup token",
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
    )
    username = forms.CharField(max_length=150, label="Administrator username")
    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, label="Last name")
    email = forms.EmailField(label="Administrator email")
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already in use.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The passwords do not match.")
        if password1 and not self.errors.get("password1"):
            candidate = User(
                username=cleaned.get("username", ""),
                email=cleaned.get("email", ""),
                first_name=cleaned.get("first_name", ""),
                last_name=cleaned.get("last_name", ""),
            )
            try:
                password_validation.validate_password(password1, user=candidate)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

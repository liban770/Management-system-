from django import forms


class StyledFormMixin:
    """Applies design-system classes and native date/time widgets to every field."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, f in self.fields.items():
            w = f.widget
            if isinstance(f, forms.DateTimeField):
                f.widget = w = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
            elif isinstance(f, forms.DateField):
                f.widget = w = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
            elif isinstance(f, forms.TimeField):
                f.widget = w = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
            if isinstance(w, (forms.CheckboxInput,)):
                cls = "checkbox"
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                cls = "input select"
            else:
                cls = "input"
            w.attrs["class"] = (w.attrs.get("class", "") + " " + cls).strip()
            if isinstance(w, forms.Textarea):
                w.attrs.setdefault("rows", 3)


class StyledForm(StyledFormMixin, forms.Form):
    pass


class StyledModelForm(StyledFormMixin, forms.ModelForm):
    pass

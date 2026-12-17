"""Forms for potluck management."""
from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, SelectField, HiddenField
from wtforms.validators import DataRequired, Optional, Length


class PotluckItemForm(FlaskForm):
    """Form for adding and editing potluck items."""

    name = StringField(
        'Item Name',
        validators=[
            DataRequired(message="Item name is required"),
            Length(min=2, max=200, message="Item name must be between 2 and 200 characters")
        ],
        render_kw={"placeholder": "e.g., Green Bean Casserole, Apple Pie"}
    )

    category = SelectField(
        'Category',
        choices=[
            ('main', '🍖 Main Dish'),
            ('side', '🥗 Side Dish'),
            ('dessert', '🍰 Dessert'),
            ('drink', '🥤 Drink'),
            ('other', '📦 Other')
        ],
        validators=[Optional()],
        default='other'
    )

    dietary_tags = HiddenField(
        'Dietary Tags',
        validators=[Optional()]
    )

    contributor_ids = HiddenField(
        'Contributors',
        validators=[Optional()]
    )

    notes = TextAreaField(
        'Notes',
        validators=[
            Optional(),
            Length(max=500, message="Notes must be less than 500 characters")
        ],
        render_kw={
            "placeholder": "e.g., Serves 8-10 people, will be hot and ready to serve",
            "rows": 3
        }
    )


class SuggestedPotluckItemForm(FlaskForm):
    """Form for adding and editing suggested potluck items (organizer-created)."""

    name = StringField(
        'Item Name',
        validators=[
            DataRequired(message="Item name is required"),
            Length(min=2, max=200, message="Item name must be between 2 and 200 characters")
        ],
        render_kw={"placeholder": "e.g., Appetizers, Main Dish, Dessert"}
    )

    category = SelectField(
        'Category',
        choices=[
            ('main', '🍖 Main Dish'),
            ('side', '🥗 Side Dish'),
            ('dessert', '🍰 Dessert'),
            ('drink', '🥤 Drink'),
            ('other', '📦 Other')
        ],
        validators=[Optional()],
        default='other'
    )

    notes = TextAreaField(
        'Description/Notes',
        validators=[
            Optional(),
            Length(max=500, message="Notes must be less than 500 characters")
        ],
        render_kw={
            "placeholder": "e.g., Something to feed 8-10 people, homemade or store-bought",
            "rows": 2
        }
    )


class ClaimSuggestedItemForm(FlaskForm):
    """Form for claiming a suggested potluck item with optional details."""

    claimer_notes = TextAreaField(
        'What are you bringing?',
        validators=[
            Optional(),
            Length(max=500, message="Notes must be less than 500 characters")
        ],
        render_kw={
            "placeholder": "e.g., Homemade mac and cheese with three cheeses",
            "rows": 2
        }
    )

    claimer_dietary_tags = HiddenField(
        'Dietary Tags',
        validators=[Optional()]
    )



class HostAddPotluckItemForm(FlaskForm):
    """Form for a host to record what a guest is bringing (e.g. from an email)."""

    person_id = SelectField(
        'Guest',
        coerce=int,
        validators=[DataRequired(message="Pick the guest who is bringing it")],
    )

    suggested_item_id = SelectField(
        'Counts toward',
        coerce=int,
        default=0,
        validators=[Optional()],
    )

    name = StringField(
        'Item Name',
        validators=[
            Optional(),
            Length(min=2, max=200, message="Item name must be between 2 and 200 characters")
        ],
        render_kw={"placeholder": "e.g., Spinach dip"}
    )

    category = SelectField(
        'Category',
        choices=[
            ('main', '🍖 Main Dish'),
            ('side', '🥗 Side Dish'),
            ('dessert', '🍰 Dessert'),
            ('drink', '🥤 Drink'),
            ('other', '📦 Other')
        ],
        validators=[Optional()],
        default='other'
    )

    dietary_tags = StringField(
        'Dietary Tags',
        validators=[Optional(), Length(max=300)],
        render_kw={"placeholder": "Optional, comma separated: vegetarian, gluten-free"}
    )

    notes = TextAreaField(
        'Notes',
        validators=[
            Optional(),
            Length(max=500, message="Notes must be less than 500 characters")
        ],
        render_kw={"placeholder": "Optional, e.g., from Aunt Sue's email: serves 12", "rows": 2}
    )

    def validate(self, extra_validators=None):
        """A new item needs a name; a suggested item already has one."""
        ok = super().validate(extra_validators=extra_validators)
        if not self.suggested_item_id.data and not (self.name.data or "").strip():
            self.name.errors = list(self.name.errors) + ["Enter what they're bringing"]
            ok = False
        return ok

    def get_dietary_tags_list(self):
        """Split the comma separated tags into a clean list."""
        raw = self.dietary_tags.data or ""
        return [t.strip() for t in raw.split(",") if t.strip()]

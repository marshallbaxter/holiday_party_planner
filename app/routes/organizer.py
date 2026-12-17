"""Organizer routes - for event creators and admins."""
from flask import Blueprint, render_template, redirect, url_for, flash, request, session, current_app, g
from app import db
from app.models import Event, Person, Household, EventAdmin, EventInvitation, RSVP, PotluckItem
from app.utils.decorators import login_required, event_admin_required
from app.forms.event_forms import EventForm
from app.forms.potluck_forms import SuggestedPotluckItemForm, HostAddPotluckItemForm
from app.services.event_service import EventService
from app.services.invitation_service import InvitationService
from app.services.notification_service import NotificationService
from app.services.rsvp_service import RSVPService
from app.services.potluck_service import PotluckService
from app.services.bring_friend_service import BringFriendService

bp = Blueprint("organizer", __name__, url_prefix="/organizer")


@bp.route("/")
@login_required
def dashboard():
    """Organizer dashboard - list all events."""
    # Get current user from session
    person_id = session.get("person_id")
    person = Person.query.get_or_404(person_id)

    # Get events where person is an admin (hosting)
    admin_records = EventAdmin.query.filter_by(
        person_id=person_id, removed_at=None
    ).all()
    hosting_events = [admin.event for admin in admin_records]

    # Get events where person's household is invited (as guest)
    invited_events_data = []

    # Get person's primary household
    household = person.primary_household

    if household:
        # Get all invitations for this household
        invitations = EventInvitation.query.filter_by(household_id=household.id).all()

        # Filter to only published events and exclude events where person is admin
        hosting_event_ids = {event.id for event in hosting_events}

        for invitation in invitations:
            event = invitation.event

            # Only show published events that the person is not hosting
            if event.is_published and event.id not in hosting_event_ids:
                # Get RSVPs for this household and event
                rsvps = RSVP.query.filter_by(
                    event_id=event.id,
                    household_id=household.id
                ).all()

                # Calculate RSVP summary
                summary = {
                    'attending': sum(1 for r in rsvps if r.status == 'attending'),
                    'not_attending': sum(1 for r in rsvps if r.status == 'not_attending'),
                    'maybe': sum(1 for r in rsvps if r.status == 'maybe'),
                    'no_response': sum(1 for r in rsvps if r.status == 'no_response'),
                }

                invited_events_data.append({
                    'event': event,
                    'invitation': invitation,
                    'rsvps': rsvps,
                    'summary': summary
                })

        # Sort by event date (upcoming first)
        invited_events_data.sort(key=lambda x: x['event'].event_date)

    return render_template(
        "organizer/dashboard.html",
        person=person,
        events=hosting_events,
        invited_events=invited_events_data,
        household=household
    )


@bp.route("/event/new", methods=["GET", "POST"])
@login_required
def create_event():
    """Create a new event."""
    form = EventForm()
    person_id = session.get("person_id")
    person = Person.query.get_or_404(person_id)

    if form.validate_on_submit():
        try:
            # Create event using EventService
            event = EventService.create_event(
                title=form.title.data,
                description=form.description.data,
                event_date=form.event_date.data,
                venue_address=form.venue_address.data,
                venue_map_url=form.venue_map_url.data,
                rsvp_deadline=form.rsvp_deadline.data,
                created_by_person_id=person.id,
                status=form.status.data
            )

            flash(f"Event '{event.title}' created successfully!", "success")
            return redirect(url_for("organizer.event_dashboard", event_uuid=event.uuid))

        except Exception as e:
            db.session.rollback()
            flash(f"Error creating event: {str(e)}", "error")

    # Set default status to draft for new events
    if not form.status.data:
        form.status.data = 'draft'

    return render_template("organizer/create_event.html", form=form)


@bp.route("/event/<uuid:event_uuid>")
@login_required
@event_admin_required
def event_dashboard(event_uuid):
    """Event management dashboard."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get invited households
    invitations = event.invitations.all()

    # Ensure all household members have RSVP records
    # This handles the case where new members are added to a household after initial invitation
    for invitation in invitations:
        RSVPService.create_rsvps_for_household(event, invitation.household)

    # Get RSVP statistics (after ensuring all RSVPs exist)
    rsvp_stats = event.get_rsvp_stats()

    # Get invitation statistics
    invitation_stats = InvitationService.get_invitation_stats(event)

    # Get brought friends for this event
    brought_friends = BringFriendService.get_friends_for_event(event)

    return render_template(
        "organizer/event_dashboard.html",
        event=event,
        rsvp_stats=rsvp_stats,
        invitations=invitations,
        invitation_stats=invitation_stats,
        brought_friends=brought_friends,
    )


@bp.route("/event/<uuid:event_uuid>/edit", methods=["GET", "POST"])
@login_required
@event_admin_required
def edit_event(event_uuid):
    """Edit event details."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()
    form = EventForm(obj=event)

    if form.validate_on_submit():
        try:
            # Update event using EventService
            EventService.update_event(
                event=event,
                title=form.title.data,
                description=form.description.data,
                event_date=form.event_date.data,
                venue_address=form.venue_address.data,
                venue_map_url=form.venue_map_url.data,
                rsvp_deadline=form.rsvp_deadline.data,
                status=form.status.data
            )

            flash(f"Event '{event.title}' updated successfully!", "success")
            return redirect(url_for("organizer.event_dashboard", event_uuid=event_uuid))

        except Exception as e:
            db.session.rollback()
            flash(f"Error updating event: {str(e)}", "error")

    return render_template("organizer/edit_event.html", event=event, form=form)


@bp.route("/event/<uuid:event_uuid>/guests")
@login_required
@event_admin_required
def manage_guests(event_uuid):
    """Manage event guests and households."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()
    invitations = event.invitations.all()

    # Get brought friends for this event
    brought_friends = BringFriendService.get_friends_for_event(event)

    return render_template(
        "organizer/manage_guests.html",
        event=event,
        invitations=invitations,
        brought_friends=brought_friends
    )


@bp.route("/event/<uuid:event_uuid>/guests/browse")
@login_required
@event_admin_required
def browse_households(event_uuid):
    """Browse available households to invite to event."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get search query from request args
    search_query = request.args.get("search", "").strip()

    # Get all households
    households_query = Household.query.order_by(Household.name)

    # Apply search filter if provided
    if search_query:
        households_query = households_query.filter(
            Household.name.ilike(f"%{search_query}%")
        )

    households = households_query.all()

    # Get set of already invited household IDs for this event
    invited_household_ids = {inv.household_id for inv in event.invitations.all()}

    # Prepare household data with invitation status
    household_data = []
    for household in households:
        household_data.append({
            "household": household,
            "is_invited": household.id in invited_household_ids,
            "member_count": len(household.active_members),
            "contacts": household.contacts_with_email,
            "has_email": len(household.contacts_with_email) > 0
        })

    return render_template(
        "organizer/browse_households.html",
        event=event,
        household_data=household_data,
        search_query=search_query,
        invited_count=len(invited_household_ids),
        total_count=len(households)
    )


@bp.route("/event/<uuid:event_uuid>/guests/invite", methods=["POST"])
@login_required
@event_admin_required
def invite_households(event_uuid):
    """Invite selected households to event."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get household IDs from form
    household_ids = request.form.getlist("household_ids")

    if not household_ids:
        flash("Please select at least one household to invite", "warning")
        return redirect(url_for("organizer.browse_households", event_uuid=event_uuid))

    # Convert to integers
    try:
        household_ids = [int(hid) for hid in household_ids]
    except ValueError:
        flash("Invalid household selection", "error")
        return redirect(url_for("organizer.browse_households", event_uuid=event_uuid))

    # Create invitations using service
    try:
        # Track which households were already invited
        existing_invitations = EventInvitation.query.filter(
            EventInvitation.event_id == event.id,
            EventInvitation.household_id.in_(household_ids)
        ).all()
        already_invited_ids = {inv.household_id for inv in existing_invitations}

        # Create invitations
        invitations = InvitationService.create_invitations_bulk(event, household_ids)

        # Count new invitations
        new_count = len(household_ids) - len(already_invited_ids)
        already_invited_count = len(already_invited_ids)

        if new_count > 0:
            flash(f"Successfully invited {new_count} household(s)!", "success")
        if already_invited_count > 0:
            flash(f"{already_invited_count} household(s) were already invited", "info")

    except Exception as e:
        db.session.rollback()
        flash(f"Error inviting households: {str(e)}", "error")

    return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/guests/<int:household_id>/remove", methods=["POST"])
@login_required
@event_admin_required
def remove_invitation(event_uuid, household_id):
    """Remove a household invitation from event."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Find the invitation
    invitation = EventInvitation.query.filter_by(
        event_id=event.id, household_id=household_id
    ).first()

    if not invitation:
        flash("Invitation not found", "error")
        return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))

    try:
        household_name = invitation.household.name

        # Delete associated RSVPs
        from app.models import RSVP
        RSVP.query.filter_by(
            event_id=event.id, household_id=household_id
        ).delete()

        # Delete invitation
        db.session.delete(invitation)
        db.session.commit()

        flash(f"Removed {household_name} from guest list", "success")

    except Exception as e:
        db.session.rollback()
        flash(f"Error removing invitation: {str(e)}", "error")

    return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/invitations")
@login_required
@event_admin_required
def manage_invitations(event_uuid):
    """Manage and send invitations to households."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()
    invitations = event.invitations.all()

    # Get invitation statistics
    invitation_stats = InvitationService.get_invitation_stats(event)

    # Get brought friends for this event
    brought_friends = BringFriendService.get_friends_for_event(event)

    # Calculate brought friends email stats
    bf_total = len(brought_friends)
    bf_email_sent = sum(1 for bf in brought_friends if bf['referral'].is_sent)
    bf_pending = sum(1 for bf in brought_friends if bf['person'].email and not bf['referral'].is_sent)
    bf_no_email = sum(1 for bf in brought_friends if not bf['person'].email)

    # Check if SMS is enabled
    sms_enabled = current_app.config.get("ENABLE_SMS", False)

    return render_template(
        "organizer/manage_invitations.html",
        event=event,
        invitations=invitations,
        invitation_stats=invitation_stats,
        brought_friends=brought_friends,
        bf_stats={
            'total': bf_total,
            'email_sent': bf_email_sent,
            'pending': bf_pending,
            'no_email': bf_no_email,
        },
        sms_enabled=sms_enabled,
    )


@bp.route("/event/<uuid:event_uuid>/invitations/send", methods=["POST"])
@login_required
@event_admin_required
def send_invitations(event_uuid):
    """Send invitations to all invited households."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get invitation stats
    stats = InvitationService.get_invitation_stats(event)

    if stats["total"] == 0:
        flash("No households have been invited yet. Please add guests first.", "warning")
        return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))

    # Determine which invitations to send based on form parameter
    send_type = request.form.get("send_type", "pending")  # "pending" or "all"

    # Check if there are any pending invitations to send (only for "pending" mode)
    if send_type == "pending" and stats["pending"] == 0:
        flash("All invitations have already been sent!", "info")
        return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))

    try:
        if send_type == "all":
            # Resend to all households
            result = InvitationService.send_invitations_bulk(event)
            action = "sent/resent"
        else:
            # Send only to pending (not yet sent)
            result = InvitationService.send_pending_invitations(event)
            action = "sent"

        success_count = result["success"]
        failure_count = result["failure"]

        if success_count > 0:
            flash(f"Successfully {action} {success_count} invitation(s)!", "success")

        if failure_count > 0:
            flash(
                f"{failure_count} invitation(s) could not be sent (households may not have email addresses).",
                "warning"
            )

        if success_count == 0 and failure_count == 0:
            flash("No invitations were sent. All households may lack email addresses.", "warning")

    except Exception as e:
        flash(f"Error sending invitations: {str(e)}", "error")

    # Determine where to redirect based on form parameter
    redirect_to = request.form.get("redirect_to", "event_dashboard")
    if redirect_to == "manage_invitations":
        return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))
    return redirect(url_for("organizer.event_dashboard", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/invitations/<int:invitation_id>/send", methods=["POST"])
@login_required
@event_admin_required
def send_single_invitation(event_uuid, invitation_id):
    """Send or resend invitation to a specific household."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the invitation
    invitation = EventInvitation.query.filter_by(
        id=invitation_id,
        event_id=event.id
    ).first_or_404()

    try:
        if InvitationService.send_invitation(invitation):
            if invitation.sent_count > 1:
                flash(f"Invitation resent to {invitation.household.name}!", "success")
            else:
                flash(f"Invitation sent to {invitation.household.name}!", "success")
        else:
            flash(
                f"Could not send invitation to {invitation.household.name}. "
                "The household may not have any email addresses.",
                "warning"
            )
    except Exception as e:
        flash(f"Error sending invitation: {str(e)}", "error")

    return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/invitations/<int:invitation_id>/resend", methods=["POST"])
@login_required
@event_admin_required
def resend_invitation(event_uuid, invitation_id):
    """Resend invitation to a specific household (from manage_guests page)."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the invitation
    invitation = EventInvitation.query.filter_by(
        id=invitation_id,
        event_id=event.id
    ).first_or_404()

    try:
        if InvitationService.resend_invitation(invitation):
            flash(f"Invitation resent to {invitation.household.name}!", "success")
        else:
            flash(
                f"Could not send invitation to {invitation.household.name}. "
                "The household may not have any email addresses.",
                "warning"
            )
    except Exception as e:
        flash(f"Error resending invitation: {str(e)}", "error")

    return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/invitations/<int:invitation_id>/send-to-person/<int:person_id>", methods=["POST"])
@login_required
@event_admin_required
def send_invitation_to_person(event_uuid, invitation_id, person_id):
    """Send invitation email to a specific person within a household."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the invitation
    invitation = EventInvitation.query.filter_by(
        id=invitation_id,
        event_id=event.id
    ).first_or_404()

    # Get the person
    person = Person.query.get_or_404(person_id)

    # Verify person belongs to the household
    if person not in invitation.household.active_members:
        flash(f"{person.full_name} is not a member of {invitation.household.name}.", "error")
        return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))

    try:
        if InvitationService.send_invitation_to_person(invitation, person):
            flash(f"Invitation sent to {person.full_name}!", "success")
        else:
            if not person.email:
                flash(
                    f"Could not send invitation to {person.full_name}. "
                    "They don't have an email address.",
                    "warning"
                )
            else:
                flash(
                    f"Could not send invitation to {person.full_name}. "
                    "Please try again.",
                    "warning"
                )
    except Exception as e:
        flash(f"Error sending invitation: {str(e)}", "error")

    return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/invitations/<int:invitation_id>/send-sms/<int:person_id>", methods=["POST"])
@login_required
@event_admin_required
def send_sms_to_person(event_uuid, invitation_id, person_id):
    """Send SMS invitation to a specific person within a household."""
    # Check if SMS is enabled
    if not current_app.config.get("ENABLE_SMS"):
        flash("SMS invitations are not enabled.", "warning")
        return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))

    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the invitation
    invitation = EventInvitation.query.filter_by(
        id=invitation_id,
        event_id=event.id
    ).first_or_404()

    # Get the person
    person = Person.query.get_or_404(person_id)

    # Verify person belongs to the household
    if person not in invitation.household.active_members:
        flash(f"{person.full_name} is not a member of {invitation.household.name}.", "error")
        return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))

    # Check if person can receive SMS
    if not person.phone:
        flash(
            f"Cannot send SMS to {person.full_name}. They don't have a phone number.",
            "warning"
        )
        return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))

    try:
        if InvitationService.send_invitation_to_person(invitation, person, channel='sms'):
            flash(f"SMS invitation sent to {person.full_name}!", "success")
        else:
            flash(
                f"Could not send SMS to {person.full_name}. Please try again.",
                "warning"
            )
    except Exception as e:
        flash(f"Error sending SMS invitation: {str(e)}", "error")

    return redirect(url_for("organizer.manage_invitations", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/rsvp/<int:rsvp_id>/resend-confirmation", methods=["POST"])
@login_required
@event_admin_required
def resend_rsvp_confirmation(event_uuid, rsvp_id):
    """Resend RSVP confirmation email to a specific person."""
    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the RSVP
    rsvp = RSVP.query.filter_by(
        id=rsvp_id,
        event_id=event.id
    ).first_or_404()

    person = rsvp.person

    # Check if person has email
    if not person.email:
        flash(
            f"Cannot send confirmation to {person.full_name}. "
            "They don't have an email address.",
            "warning"
        )
        return redirect(url_for("organizer.event_dashboard", event_uuid=event_uuid))

    try:
        if NotificationService.send_rsvp_confirmation(rsvp):
            flash(f"RSVP confirmation email sent to {person.full_name}!", "success")
        else:
            flash(
                f"Could not send confirmation to {person.full_name}. "
                "Please try again.",
                "warning"
            )
    except Exception as e:
        flash(f"Error sending confirmation: {str(e)}", "error")

    return redirect(url_for("organizer.event_dashboard", event_uuid=event_uuid))


def _safe_next_url(target):
    """Only allow redirects back to a path on this site."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Organizer login (password or magic link)."""
    next_url = _safe_next_url(request.values.get("next"))

    # Already signed in: don't ask again, just go where they were headed
    if request.method == "GET":
        person_id = session.get("person_id")
        if person_id and Person.query.get(person_id):
            return redirect(next_url or url_for("organizer.dashboard"))

    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        if not email:
            flash("Email is required", "error")
            return redirect(url_for("organizer.login"))

        # Find person by email
        person = Person.query.filter_by(email=email).first()

        if not person:
            flash("No account found with that email address", "error")
            return redirect(url_for("organizer.login"))

        # Check if password was provided (password login)
        if password:
            if person.check_password(password):
                # Successful password login
                session.permanent = True  # Make session persistent across restarts
                session["person_id"] = person.id
                session.pop("switcher_person_id", None)
                flash(f"Welcome back, {person.first_name}!", "success")
                return redirect(next_url or url_for("organizer.dashboard"))
            else:
                flash("Incorrect password", "error")
                return redirect(url_for("organizer.login"))
        else:
            # Magic link login
            from app.services.auth_service import AuthService
            from app.services.notification_service import NotificationService

            # Create magic link token
            token = AuthService.create_magic_link_token(person)

            if not token:
                flash(
                    "Too many login attempts. Please try again later or use password login.",
                    "error"
                )
                return redirect(url_for("organizer.login"))

            # Send magic link email
            if NotificationService.send_magic_link_email(person, token):
                flash(
                    f"A login link has been sent to {person.email}. Please check your email.",
                    "success"
                )
            else:
                flash(
                    "Unable to send login link. Please try password login or contact support.",
                    "error"
                )

            return redirect(url_for("organizer.login"))

    return render_template("organizer/login.html")


@bp.route("/logout")
def logout():
    """Logout organizer."""
    session.clear()
    flash("You have been logged out", "success")
    return redirect(url_for("public.index"))


@bp.route("/verify-magic-link/<token>")
def verify_magic_link(token):
    """Verify magic link token and log user in."""
    from app.services.auth_service import AuthService

    person = AuthService.verify_magic_link_token(token)

    if person:
        # Successful magic link login
        session.permanent = True
        session["person_id"] = person.id
        session.pop("switcher_person_id", None)
        flash(f"Welcome back, {person.first_name}!", "success")
        return redirect(url_for("organizer.dashboard"))
    else:
        flash("Invalid or expired login link. Please request a new one.", "error")
        return redirect(url_for("organizer.login"))


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Request password reset email."""
    if request.method == "POST":
        email = request.form.get("email")

        if not email:
            flash("Email is required", "error")
            return redirect(url_for("organizer.forgot_password"))

        # Find person by email
        person = Person.query.filter_by(email=email).first()

        # Always show success message (security best practice - don't reveal if email exists)
        flash(
            "If an account exists with that email, you will receive a password reset link shortly.",
            "success"
        )

        # Only send email if person exists
        if person:
            from app.services.auth_service import AuthService
            from app.services.notification_service import NotificationService

            # Create password reset token
            token = AuthService.create_password_reset_token(person)

            # Send password reset email (only if not rate limited)
            if token:
                NotificationService.send_password_reset_email(person, token)

        return redirect(url_for("organizer.login"))

    return render_template("organizer/forgot_password.html")


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    """Reset password with token."""
    from app.services.auth_service import AuthService

    # Verify token
    auth_token = AuthService.verify_password_reset_token(token)

    if not auth_token:
        flash("Invalid or expired password reset link. Please request a new one.", "error")
        return redirect(url_for("organizer.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password")
        confirm_password = request.form.get("confirm_password")

        if not password or not confirm_password:
            flash("Both password fields are required", "error")
            return redirect(url_for("organizer.reset_password", token=token))

        if password != confirm_password:
            flash("Passwords do not match", "error")
            return redirect(url_for("organizer.reset_password", token=token))

        if len(password) < 8:
            flash("Password must be at least 8 characters long", "error")
            return redirect(url_for("organizer.reset_password", token=token))

        # Update password
        person = auth_token.person
        person.set_password(password)
        db.session.commit()

        # Mark token as used
        AuthService.use_password_reset_token(auth_token)

        flash("Your password has been reset successfully. You can now log in.", "success")
        return redirect(url_for("organizer.login"))

    return render_template("organizer/reset_password.html", token=token)


@bp.route("/dev/switch-user/<int:person_id>", methods=["POST"])
def dev_switch_user(person_id):
    """Switch to a different user. Only for accounts in SWITCH_USER_EMAILS."""
    from flask import abort
    from app.utils.decorators import switch_user_operator

    operator = switch_user_operator()
    if not operator:
        abort(404)

    # Find the person
    person = Person.query.get(person_id)
    if not person:
        flash("User not found", "error")
        return redirect(url_for("organizer.dashboard"))

    # Check if person has a password (is an organizer)
    if not person.password_hash:
        flash("Cannot switch to a user without login credentials", "error")
        return redirect(url_for("organizer.dashboard"))

    # Get the current URL to redirect back to
    next_url = _safe_next_url(request.form.get("next")) or url_for("organizer.dashboard")

    # Remember who really signed in, so they can switch back later
    if person.id == operator.id:
        session.pop("switcher_person_id", None)
    else:
        session["switcher_person_id"] = operator.id

    # Switch the session to the new user
    session["person_id"] = person.id
    session.permanent = True

    flash(f"Switched to {person.full_name}", "success")
    return redirect(next_url)


# ==================== Potluck Management Routes ====================


@bp.route("/event/<uuid:event_uuid>/potluck")
@login_required
@event_admin_required
def manage_potluck(event_uuid):
    """Manage potluck items for an event."""
    event = g.current_event

    # Get suggested items grouped by category
    suggested_items_by_category = PotluckService.get_suggested_items_by_category(event)

    # Get freeform items grouped by category
    freeform_items_by_category = PotluckService.get_freeform_items_by_category(event)

    # Category display names
    category_names = {
        "main": "Main Dishes",
        "side": "Side Dishes",
        "dessert": "Desserts",
        "drink": "Beverages",
        "other": "Other",
    }

    # Create form for adding new suggested items
    form = SuggestedPotluckItemForm()

    # Form for recording an item on a guest's behalf
    host_form = _build_host_add_form(event)

    return render_template(
        "organizer/manage_potluck.html",
        event=event,
        suggested_items_by_category=suggested_items_by_category,
        freeform_items_by_category=freeform_items_by_category,
        category_names=category_names,
        form=form,
        host_form=host_form,
    )


def _build_host_add_form(event):
    """Build the host "add an item for a guest" form with this event's choices."""
    host_form = HostAddPotluckItemForm(prefix="host")
    host_form.person_id.choices = [(0, "Choose a guest…")] + [
        (p.id, p.full_name) for p in PotluckService.get_event_guests(event)
    ]
    host_form.suggested_item_id.choices = [(0, "A new item (not on the suggested list)")] + [
        (item.id, f"Suggested: {item.name}")
        for item in PotluckService.get_suggested_items(event)
    ]
    return host_form


@bp.route("/event/<uuid:event_uuid>/potluck/host-add", methods=["POST"])
@login_required
@event_admin_required
def host_add_potluck_item(event_uuid):
    """Record a potluck item for a guest (e.g. they emailed what they're bringing)."""
    event = g.current_event
    form = _build_host_add_form(event)

    if not form.validate_on_submit():
        for field, errors in form.errors.items():
            label = getattr(form, field).label.text if hasattr(form, field) else field
            for error in errors:
                flash(f"{label}: {error}", "error")
        return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))

    guest_ids = {pid for pid, _ in form.person_id.choices if pid}
    if form.person_id.data not in guest_ids:
        flash("Pick a guest who is invited to this event.", "error")
        return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))
    person = Person.query.get_or_404(form.person_id.data)

    suggested_item = None
    if form.suggested_item_id.data:
        suggested_item = PotluckItem.query.get_or_404(form.suggested_item_id.data)

    name = (form.name.data or "").strip() or None
    notes = (form.notes.data or "").strip() or None

    item, created = PotluckService.host_add_item_for_guest(
        event,
        person,
        name=name,
        category=form.category.data,
        notes=notes,
        dietary_tags=form.get_dietary_tags_list(),
        suggested_item=suggested_item,
    )

    if suggested_item is not None and not created:
        flash(f"{person.full_name} is already signed up for '{item.name}'.", "warning")
    elif suggested_item is not None:
        flash(f"Signed {person.full_name} up for '{item.name}'.", "success")
    else:
        flash(f"Added '{item.name}' for {person.full_name}.", "success")

    return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/potluck/item/<int:item_id>/delete", methods=["POST"])
@login_required
@event_admin_required
def delete_guest_item(event_uuid, item_id):
    """Remove a guest contribution (e.g. one a host added by mistake)."""
    event = g.current_event
    item = PotluckItem.query.get_or_404(item_id)

    if item.event_id != event.id or item.is_suggested:
        flash("Item not found.", "error")
        return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))

    item_name = item.name
    PotluckService.delete_item(item)
    flash(f"Removed '{item_name}'.", "success")
    return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/potluck/suggested/add", methods=["POST"])
@login_required
@event_admin_required
def add_suggested_item(event_uuid):
    """Add a suggested potluck item."""
    event = g.current_event
    form = SuggestedPotluckItemForm()

    if form.validate_on_submit():
        PotluckService.create_suggested_item(
            event=event,
            name=form.name.data,
            category=form.category.data,
            notes=form.notes.data,
        )
        flash(f"Suggested item '{form.name.data}' added successfully.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/potluck/suggested/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
@event_admin_required
def edit_suggested_item(event_uuid, item_id):
    """Edit a suggested potluck item."""
    event = g.current_event
    item = PotluckItem.query.get_or_404(item_id)

    # Verify item belongs to this event and is a suggested item
    if item.event_id != event.id or not item.is_suggested:
        flash("Item not found.", "error")
        return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))

    form = SuggestedPotluckItemForm(obj=item)

    if form.validate_on_submit():
        PotluckService.update_suggested_item(
            item,
            name=form.name.data,
            category=form.category.data,
            notes=form.notes.data,
        )
        flash(f"Suggested item '{form.name.data}' updated successfully.", "success")
        return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))

    return render_template(
        "organizer/edit_suggested_item.html",
        event=event,
        item=item,
        form=form,
    )


@bp.route("/event/<uuid:event_uuid>/potluck/suggested/<int:item_id>/delete", methods=["POST"])
@login_required
@event_admin_required
def delete_suggested_item(event_uuid, item_id):
    """Delete a suggested potluck item."""
    event = g.current_event
    item = PotluckItem.query.get_or_404(item_id)

    # Verify item belongs to this event and is a suggested item
    if item.event_id != event.id or not item.is_suggested:
        flash("Item not found.", "error")
        return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))

    item_name = item.name
    PotluckService.delete_suggested_item(item)
    flash(f"Suggested item '{item_name}' deleted successfully.", "success")

    return redirect(url_for("organizer.manage_potluck", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/friends/<int:referral_id>/resend", methods=["POST"])
@login_required
@event_admin_required
def resend_friend_invitation(event_uuid, referral_id):
    """Resend invitation email to a brought friend."""
    from app.models.guest_referral import GuestReferral
    from app.services.notification_service import NotificationService

    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the referral
    referral = GuestReferral.query.filter_by(
        id=referral_id,
        event_id=event.id
    ).first_or_404()

    friend_person = referral.referred

    if not friend_person.email:
        flash(f"Cannot send invitation to {friend_person.full_name} - no email address on file.", "warning")
        return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))

    try:
        if NotificationService.send_friend_invitation_email(referral, friend_person):
            # Update referral sent tracking
            from datetime import datetime
            if not referral.sent_at:
                referral.sent_at = datetime.utcnow()
            referral.sent_count = (referral.sent_count or 0) + 1
            referral.last_sent_at = datetime.utcnow()
            db.session.commit()
            flash(f"Invitation resent to {friend_person.full_name}!", "success")
        else:
            flash(f"Could not send invitation to {friend_person.full_name}. Please try again.", "warning")
    except Exception as e:
        flash(f"Error resending invitation: {str(e)}", "error")

    return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))


@bp.route("/event/<uuid:event_uuid>/friends/<int:referral_id>/remove", methods=["POST"])
@login_required
@event_admin_required
def remove_brought_friend(event_uuid, referral_id):
    """Remove a brought friend from the event."""
    from app.models.guest_referral import GuestReferral

    event = Event.query.filter_by(uuid=str(event_uuid)).first_or_404()

    # Get the referral
    referral = GuestReferral.query.filter_by(
        id=referral_id,
        event_id=event.id
    ).first_or_404()

    friend_name = referral.referred.full_name

    try:
        if BringFriendService.remove_friend(referral):
            flash(f"{friend_name} has been removed from this event.", "success")
        else:
            flash(f"Could not remove {friend_name}. Please try again.", "warning")
    except Exception as e:
        flash(f"Error removing guest: {str(e)}", "error")

    return redirect(url_for("organizer.manage_guests", event_uuid=event_uuid))


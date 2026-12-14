from collections import defaultdict

from django.shortcuts import render, redirect
from django.contrib.auth import login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.contrib import messages
from django.db.models import Q, Count
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from projects.models import AgentTimeEntry, ProjectTask
from .security import (
    authenticate_login,
    clear_failed_attempts,
    get_client_ip,
    is_login_locked,
    record_login_attempt,
    write_audit_log,
)
from .permissions import (
    is_admin_user,
    is_management_user,
    management_required,
    can_manage_overtime,
    can_view_all_overtime,
    can_view_overtime_for,
)
from .uploads import validate_avatar_upload, store_user_avatar

User = get_user_model()


def _format_seconds(total_seconds):
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()
        client_ip = get_client_ip(request)

        if is_login_locked(username, client_ip):
            return render(
                request,
                'login.html',
                {'error': "Compte temporairement bloqué. Réessayez dans 15 minutes."}
            )

        user = authenticate_login(request, username, password)

        if user is not None:
            # Après la fin de service : les agents peuvent se reconnecter (consultation / urgente).
            # La présence du jour (arrivées + départ fin de service) reste intacte en base.
            record_login_attempt(username, client_ip, True)
            clear_failed_attempts(username, client_ip)
            login(request, user)
            # Animation « Bonne Année » une fois après chaque connexion (période festive)
            request.session['show_new_year_greeting'] = True
            write_audit_log(user, "login_success", path=request.path, method="POST")
            try:
                has_open_work = AgentTimeEntry.objects.filter(
                    user=user,
                    entry_type='work',
                    ended_at__isnull=True,
                ).exists()
                if not has_open_work:
                    AgentTimeEntry.objects.create(
                        user=user,
                        entry_type='work',
                        started_at=timezone.now(),
                    )
            except Exception:
                # Silently continue if AgentTimeEntry creation fails (e.g., migrations not run)
                pass
            return redirect('dashboard')
        else:
            record_login_attempt(username, client_ip, False)
            return render(request, 'login.html', {'error': 'Identifiants invalides'})
    
    return render(request, 'login.html')


@require_http_methods(["GET", "POST"])
def logout_view(request):
    # Préférer POST+CSRF ; GET conservé temporairement pour compatibilité liens anciens
    if request.user.is_authenticated:
        now = timezone.now()
        open_entries = AgentTimeEntry.objects.filter(
            user=request.user,
            entry_type__in=['work', 'pause', 'task'],
            ended_at__isnull=True,
        )
        for entry in open_entries:
            elapsed = int((now - entry.started_at).total_seconds())
            entry.duration_seconds = entry.duration_seconds + max(elapsed, 0)
            entry.ended_at = now
            entry.save(update_fields=['duration_seconds', 'ended_at'])

    write_audit_log(request.user, "logout", path=request.path, method=request.method)
    logout(request)
    return redirect('login')


@login_required(login_url='login')
def profile_view(request):
    user = request.user

    if request.method == 'POST':
        action = request.POST.get('action', 'update')

        if action == 'remove_avatar':
            if user.avatar:
                try:
                    user.avatar.delete(save=False)
                except Exception:
                    # Cloudinary / stockage : ne pas bloquer la suppression en base
                    pass
                user.avatar = None
                user.save(update_fields=['avatar'])
            messages.success(request, 'Photo de profil supprimée.')
            return redirect('profile')

        if action == 'change_password':
            current_password = request.POST.get('current_password', '')
            new_password = request.POST.get('new_password', '')
            confirm_password = request.POST.get('confirm_password', '')

            if not user.check_password(current_password):
                messages.error(request, 'Mot de passe actuel incorrect.')
                return redirect('profile')
            if len(new_password) < 10:
                messages.error(request, 'Le nouveau mot de passe doit contenir au moins 10 caractères.')
                return redirect('profile')
            if new_password != confirm_password:
                messages.error(request, 'La confirmation ne correspond pas.')
                return redirect('profile')
            try:
                validate_password(new_password, user)
            except ValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)
                return redirect('profile')

            user.set_password(new_password)
            user.save(update_fields=['password'])
            from django.contrib.auth import update_session_auth_hash
            update_session_auth_hash(request, user)
            messages.success(request, 'Mot de passe mis à jour.')
            return redirect('profile')

        first_name = request.POST.get('first_name', '').strip()[:150]
        last_name = request.POST.get('last_name', '').strip()[:150]
        phone = request.POST.get('phone', '').strip()
        avatar_file = request.FILES.get('avatar')

        if len(phone) > 40:
            messages.error(request, 'Le numéro de téléphone est trop long (40 caractères max).')
            return redirect('profile')

        user.first_name = first_name
        user.last_name = last_name
        user.phone = phone

        if avatar_file:
            avatar_error = validate_avatar_upload(avatar_file)
            if avatar_error:
                messages.error(request, avatar_error)
                return redirect('profile')

            # Sauver d'abord les champs texte, puis la photo
            try:
                user.save(update_fields=['first_name', 'last_name', 'phone'])
            except Exception:
                pass

            upload_error = store_user_avatar(user, avatar_file)
            if upload_error:
                messages.error(request, upload_error)
                return redirect('profile')

            messages.success(request, 'Profil et photo mis à jour avec succès.')
            return redirect('profile')

        try:
            user.save()
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Échec enregistrement profil')
            messages.error(request, "Impossible d’enregistrer le profil. Réessayez.")
            return redirect('profile')

        messages.success(request, 'Profil mis à jour avec succès.')
        return redirect('profile')

    return render(request, 'profile.html', {
        'profile_user': user,
    })


@login_required(login_url='login')
def users_directory(request):
    is_management = is_management_user(request.user)
    is_admin = is_admin_user(request.user)

    if request.method == 'POST':
        if not is_admin:
            messages.error(request, "Vous n'avez pas la permission de gérer les utilisateurs.")
            return redirect('users_list')

        action = request.POST.get('action', 'create').strip()

        if action == 'delete':
            user_id = request.POST.get('user_id', '').strip()
            delete_confirm = request.POST.get('delete_confirm', '').strip().upper()

            if delete_confirm != 'SUPPRIMER':
                messages.error(request, "Confirmation invalide. Tapez SUPPRIMER pour confirmer.")
                return redirect('users_list')

            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                messages.error(request, "Utilisateur introuvable.")
                return redirect('users_list')

            if user.id == request.user.id:
                messages.error(request, "Vous ne pouvez pas supprimer votre propre compte.")
                return redirect('users_list')

            if user.is_superuser and User.objects.filter(is_superuser=True).count() <= 1:
                messages.error(request, "Impossible de supprimer le dernier administrateur.")
                return redirect('users_list')

            username = user.username
            user.delete()
            messages.success(request, f"Utilisateur « {username} » supprimé.")
            write_audit_log(
                request.user,
                'user_delete',
                path=request.path,
                method='POST',
                metadata={'target_username': username, 'target_user_id': user_id},
            )
            return redirect('users_list')

        if action == 'update':
            user_id = request.POST.get('user_id', '').strip()
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                messages.error(request, "Utilisateur introuvable.")
                return redirect('users_list')

            email = request.POST.get('email', '').strip()
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            phone = request.POST.get('phone', '').strip()
            role = request.POST.get('role', user.role).strip() or user.role
            org_group = (
                request.POST.get('department', '').strip()
                or request.POST.get('org_group', user.org_group).strip()
                or user.org_group
            )
            direction = request.POST.get('direction', user.direction).strip() or user.direction
            competency_profile = (
                request.POST.get('competency_profile', user.competency_profile).strip()
                or user.competency_profile
            )
            password = request.POST.get('password', '')
            is_active = request.POST.get('is_active') == 'on'

            errors = []
            if not email:
                errors.append("L'email est requis.")
            elif User.objects.filter(email=email).exclude(id=user.id).exists():
                errors.append("Cet email est déjà utilisé.")

            valid_roles = [value for value, _ in User.ROLE_CHOICES]
            valid_departments = [value for value, _ in User.DEPARTMENT_CHOICES]
            valid_directions = [value for value, _ in User.DIRECTION_CHOICES]
            valid_competencies = [value for value, _ in User.COMPETENCY_PROFILE_CHOICES]
            if role not in valid_roles:
                errors.append("Le rôle sélectionné est invalide.")
            if org_group not in valid_departments:
                errors.append("Le département sélectionné est invalide.")
            if direction not in valid_directions:
                errors.append("La branche sélectionnée est invalide.")
            if not competency_profile or competency_profile == 'auto':
                errors.append("Choisissez le profil métier de l'agent (obligatoire, pas d'auto).")
            elif competency_profile not in valid_competencies:
                errors.append("Le profil métier sélectionné est invalide.")

            if user.id == request.user.id and role != 'admin':
                errors.append("Vous ne pouvez pas retirer votre propre rôle administrateur.")

            if password and len(password) < 10:
                errors.append("Le mot de passe doit contenir au moins 10 caractères.")

            if password:
                try:
                    validate_password(password, user)
                except ValidationError as exc:
                    errors.extend(exc.messages)

            if errors:
                for error in errors:
                    messages.error(request, error)
                return redirect('users_list')

            user.email = email
            user.first_name = first_name
            user.last_name = last_name
            user.phone = phone
            user.role = role
            user.org_group = org_group
            user.direction = direction
            user.competency_profile = competency_profile
            user.is_active = is_active
            if password:
                user.set_password(password)
            user.save()
            messages.success(request, f"Utilisateur « {user.username} » mis à jour.")
            return redirect('users_list')

        # action == 'create'
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        password = request.POST.get('password', '')
        role = request.POST.get('role', 'agent').strip() or 'agent'
        org_group = (
            request.POST.get('department', '').strip()
            or request.POST.get('org_group', 'technique').strip()
            or 'technique'
        )
        direction = request.POST.get('direction', 'metal_design').strip() or 'metal_design'
        competency_profile = request.POST.get('competency_profile', '').strip()

        errors = []
        if not username:
            errors.append("Le nom d'utilisateur est requis.")
        elif User.objects.filter(username=username).exists():
            errors.append("Ce nom d'utilisateur existe déjà.")

        if not email:
            errors.append("L'email est requis.")
        elif User.objects.filter(email=email).exists():
            errors.append("Cet email existe déjà.")

        valid_roles = [value for value, _ in User.ROLE_CHOICES]
        valid_departments = [value for value, _ in User.DEPARTMENT_CHOICES]
        valid_directions = [value for value, _ in User.DIRECTION_CHOICES]
        valid_competencies = [value for value, _ in User.COMPETENCY_PROFILE_CHOICES]
        if role not in valid_roles:
            errors.append("Le rôle sélectionné est invalide.")
        if org_group not in valid_departments:
            errors.append("Le département sélectionné est invalide.")
        if direction not in valid_directions:
            errors.append("La branche sélectionnée est invalide.")
        if not competency_profile or competency_profile == 'auto':
            errors.append("Choisissez le profil métier de l'agent (obligatoire, pas d'auto).")
        elif competency_profile not in valid_competencies:
            errors.append("Le profil métier sélectionné est invalide.")
        if not password:
            errors.append("Le mot de passe est requis.")
        elif len(password) < 10:
            errors.append("Le mot de passe doit contenir au moins 10 caractères.")
        else:
            try:
                # validate against configured Django validators
                pseudo_user = User(username=username, email=email, first_name=first_name, last_name=last_name)
                validate_password(password, pseudo_user)
            except ValidationError as exc:
                errors.extend(exc.messages)

        if errors:
            for error in errors:
                messages.error(request, error)
            return redirect('users_list')

        User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            phone=phone,
            role=role,
            org_group=org_group,
            direction=direction,
            competency_profile=competency_profile,
        )
        messages.success(request, "Utilisateur créé avec succès.")
        write_audit_log(
            request.user,
            'user_create',
            path=request.path,
            method='POST',
            metadata={'username': username, 'role': role},
        )
        return redirect('users_list')

    users = User.objects.all().order_by('username')

    query = request.GET.get('q', '').strip()
    role = request.GET.get('role', '').strip()
    org_group = (
        request.GET.get('department', '').strip()
        or request.GET.get('org_group', '').strip()
    )
    direction = request.GET.get('direction', '').strip()

    if query:
        users = users.filter(
            Q(username__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(email__icontains=query)
        )

    if role:
        users = users.filter(role=role)

    if org_group:
        users = users.filter(org_group=org_group)

    if direction:
        users = users.filter(direction=direction)

    count_qs = User.objects.all().order_by()
    if query:
        count_qs = count_qs.filter(
            Q(username__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(email__icontains=query)
        )
    if role:
        count_qs = count_qs.filter(role=role)
    if direction:
        count_qs = count_qs.filter(direction=direction)

    department_counts = dict(
        count_qs.values('org_group').annotate(total=Count('id')).values_list('org_group', 'total')
    )
    department_tabs = [
        {
            'value': value,
            'label': label,
            'count': department_counts.get(value, 0),
        }
        for value, label in User.DEPARTMENT_CHOICES
    ]
    total_agents_count = count_qs.count()

    now = timezone.now()
    user_ids = [u.id for u in users]
    entries_by_user = defaultdict(list)
    if user_ids:
        for entry in AgentTimeEntry.objects.filter(user_id__in=user_ids).only(
            'user_id', 'entry_type', 'duration_seconds', 'started_at', 'ended_at'
        ):
            entries_by_user[entry.user_id].append(entry)

    task_counts = {
        row['assigned_to_id']: row
        for row in ProjectTask.objects.filter(assigned_to_id__in=user_ids)
        .values('assigned_to_id')
        .annotate(
            pending=Count('id', filter=Q(status='pending')),
            in_progress=Count('id', filter=Q(status='in_progress')),
            done=Count('id', filter=Q(status='done')),
            total=Count('id'),
        )
    }
    current_tasks = {}
    for task in (
        ProjectTask.objects.filter(assigned_to_id__in=user_ids, status='in_progress')
        .order_by('assigned_to_id', '-updated_at')
    ):
        current_tasks.setdefault(task.assigned_to_id, task)

    for user in users:
        entries = entries_by_user.get(user.id, [])
        task_durations = [
            entry.duration_seconds
            for entry in entries
            if entry.entry_type == 'task' and entry.ended_at is not None
        ]
        avg_task_seconds = int(sum(task_durations) / len(task_durations)) if task_durations else 0
        total_task_seconds = sum(task_durations)

        work_seconds = 0
        pause_seconds = 0
        for entry in entries:
            if entry.entry_type == 'work':
                work_seconds += (
                    entry.duration_seconds + max(int((now - entry.started_at).total_seconds()), 0)
                    if entry.ended_at is None else entry.duration_seconds
                )
            elif entry.entry_type == 'pause':
                pause_seconds += (
                    entry.duration_seconds + max(int((now - entry.started_at).total_seconds()), 0)
                    if entry.ended_at is None else entry.duration_seconds
                )

        performance = int(min(100, round((total_task_seconds / work_seconds) * 100))) if work_seconds else 0
        counts = task_counts.get(user.id, {})
        user.performance_score = performance
        user.avg_task_time = _format_seconds(avg_task_seconds)
        user.work_time_total = _format_seconds(work_seconds)
        user.pause_time_total = _format_seconds(pause_seconds)
        user.task_pending = counts.get('pending', 0)
        user.task_in_progress = counts.get('in_progress', 0)
        user.task_done = counts.get('done', 0)
        user.task_total = counts.get('total', 0)
        user.current_task = current_tasks.get(user.id)

    full_name = request.user.get_display_name()
    profile_progress = 0
    current_project = None
    tasks = []
    time_stats = []

    context = {
        'users': users,
        'query': query,
        'selected_role': role,
        'selected_department': org_group,
        'selected_org_group': org_group,
        'selected_direction': direction,
        'role_choices': User.ROLE_CHOICES,
        'department_choices': User.DEPARTMENT_CHOICES,
        'org_group_choices': User.DEPARTMENT_CHOICES,
        'department_tabs': department_tabs,
        'org_group_tabs': department_tabs,
        'total_agents_count': total_agents_count,
        'direction_choices': User.DIRECTION_CHOICES,
        'competency_profile_choices': User.COMPETENCY_PROFILE_CHOICES,
        'full_name': full_name,
        'profile_progress': profile_progress,
        'current_project': current_project,
        'tasks': tasks,
        'time_stats': time_stats,
        'is_admin': is_admin,
        'is_management': is_management,
    }
    return render(request, 'users.html', context)


@login_required(login_url='login')
def presence_dashboard(request):
    """Présence : direction voit tout le monde ; agent voit uniquement sa fiche."""
    from .presence import (
        SCHEDULE_SUMMARY_LABEL,
        build_agent_login_chart,
        build_agent_presence_summary,
        build_agent_rhythm_charts,
        build_presence_sessions,
        parse_presence_date,
        work_schedule_for_day,
    )

    try:
        from hr.permissions import can_view_all_hr_presence
        can_view_all = can_view_all_hr_presence(request.user)
    except Exception:
        can_view_all = is_management_user(request.user)
    selected_date = parse_presence_date(request.GET.get('date', '').strip())
    selected_month = selected_date.strftime('%Y-%m')

    if can_view_all:
        visible_users = list(
            User.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username')
        )
        agent_id_raw = request.GET.get('agent', '').strip()
        selected_agent = None
        if agent_id_raw.isdigit():
            selected_agent = next((u for u in visible_users if u.id == int(agent_id_raw)), None)
        # Pas de fiche par défaut : on ouvre uniquement après clic sur un nom.
        agent_explicit = selected_agent is not None
    else:
        visible_users = [request.user]
        selected_agent = request.user
        agent_explicit = True

    sessions = build_presence_sessions(selected_date)
    summary = build_agent_presence_summary(selected_date, visible_users)
    present_count = sum(1 for row in summary if row['present_today'])
    absent_count = sum(1 for row in summary if not row['present_today'])
    late_count = sum(1 for row in summary if row.get('arrival_status') == 'late')
    online_count = sum(
        1 for row in summary
        if row['present_today'] and row.get('departure_status') == 'online'
    )

    agent_day_sessions = []
    agent_day_summary = None
    if selected_agent:
        agent_day_sessions = [row for row in sessions if row['user'].id == selected_agent.id]
        agent_day_summary = next(
            (row for row in summary if row['user'].id == selected_agent.id),
            None,
        )

    chart_data = {'labels': [], 'counts': [], 'total': 0}
    day_schedule = work_schedule_for_day(selected_date)
    rhythm_data = {
        'labels': [],
        'arrival_hours': [],
        'departure_hours': [],
        'arrival_ref': [],
        'departure_ref': [],
        'presence_flags': [],
        'work_start': day_schedule.start_hour if day_schedule.is_open else 8.5,
        'work_end': day_schedule.end_hour if day_schedule.is_open else 17.5,
        'work_start_label': day_schedule.start_label if day_schedule.is_open else '08:30',
        'work_end_label': day_schedule.end_label if day_schedule.is_open else '17:30',
        'stats': {},
        'absence_chart': {'labels': ['Présents', 'Absents'], 'values': [0, 0]},
    }
    if selected_agent:
        chart_data = build_agent_login_chart(selected_agent, selected_date, days=14)
        rhythm_data = build_agent_rhythm_charts(selected_agent, selected_date, days=14)

    return render(request, 'presence.html', {
        'selected_date': selected_date.isoformat(),
        'selected_month': selected_month,
        'is_today': selected_date == timezone.localdate(),
        'agents': visible_users,
        'selected_agent': selected_agent,
        'agent_explicit': agent_explicit,
        'agent_day_sessions': agent_day_sessions,
        'agent_day_summary': agent_day_summary,
        'summary': summary if can_view_all else [],
        'present_count': present_count,
        'online_count': online_count,
        'late_count': late_count,
        'absent_count': absent_count,
        'chart_data': chart_data,
        'rhythm_data': rhythm_data,
        'work_start_label': day_schedule.start_label if day_schedule.is_open else '08:30',
        'work_end_label': day_schedule.end_label if day_schedule.is_open else '17:30',
        'day_schedule_open': day_schedule.is_open,
        'day_schedule_label': day_schedule.range_label,
        'schedule_summary_label': SCHEDULE_SUMMARY_LABEL,
        'can_view_all_presence': can_view_all,
    })


def _presence_can_access_agent(request, agent_id):
    """Direction / DRH : tout le monde. Agent : uniquement son propre dossier."""
    try:
        from hr.permissions import can_view_all_hr_presence
        if can_view_all_hr_presence(request.user):
            return True
    except Exception:
        if is_management_user(request.user):
            return True
    return int(agent_id) == request.user.id


def _presence_monthly_payload(request, agent_id):
    from .presence import build_agent_monthly_sessions, parse_presence_date, parse_presence_month

    if not _presence_can_access_agent(request, agent_id):
        return None

    try:
        agent = User.objects.get(pk=agent_id, is_active=True)
    except User.DoesNotExist:
        return None

    fallback = parse_presence_date(request.GET.get('date', '').strip())
    year, month = parse_presence_month(request.GET.get('month', '').strip(), fallback)
    return build_agent_monthly_sessions(agent, year, month)


@login_required(login_url='login')
def presence_pdf(request, agent_id):
    from django.http import HttpResponse, HttpResponseForbidden
    from .pdf import build_presence_monthly_pdf

    if not _presence_can_access_agent(request, agent_id):
        return HttpResponseForbidden("Vous ne pouvez consulter que votre propre présence.")

    payload = _presence_monthly_payload(request, agent_id)
    if not payload:
        return HttpResponseForbidden('Agent introuvable')

    pdf_bytes = build_presence_monthly_pdf(payload)
    filename = f"presence_{payload['agent'].username}_{payload['year']}{payload['month']:02d}.pdf"
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required(login_url='login')
def presence_a4_view(request, agent_id):
    from django.http import HttpResponseForbidden

    if not _presence_can_access_agent(request, agent_id):
        return HttpResponseForbidden("Vous ne pouvez consulter que votre propre présence.")

    payload = _presence_monthly_payload(request, agent_id)
    if not payload:
        return HttpResponseForbidden('Agent introuvable')

    return render(request, 'presence_a4.html', {
        **payload,
        'selected_month': f"{payload['year']}-{payload['month']:02d}",
    })


def _parse_decimal_days(raw):
    from decimal import Decimal, InvalidOperation
    value = (raw or '').strip().replace(',', '.')
    if not value:
        return None
    try:
        days = Decimal(value)
    except InvalidOperation:
        return None
    if days <= 0 or days > 31:
        return None
    return days.quantize(Decimal('0.01'))


def _overtime_visible_users(request):
    if can_view_all_overtime(request.user):
        return list(User.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username'))
    return [request.user]


def _overtime_context(request):
    from datetime import datetime
    from .overtime import (
        build_overtime_summary,
        format_days_label,
        parse_overtime_period,
    )
    from .models import OvertimeDayEntry
    from .presence import parse_presence_date

    # Par défaut : année en cours (évite l’impression que les HS « ont disparu »
    # quand on arrive sur un mois sans saisie).
    period_key = (request.GET.get('period') or 'year').strip().lower()
    anchor = parse_presence_date(request.GET.get('date', '').strip())
    period_key, start, end, period_label = parse_overtime_period(period_key, anchor)
    visible_users = _overtime_visible_users(request)

    agent_filter = request.GET.get('agent', '').strip()
    selected_agent = None
    if agent_filter.isdigit() and can_view_all_overtime(request.user):
        selected_agent = next((u for u in visible_users if u.id == int(agent_filter)), None)
        if selected_agent:
            visible_users = [selected_agent]

    summary_rows, grand_total = build_overtime_summary(visible_users, start, end)
    # Afficher d’abord (et surtout) les collaborateurs qui ont des jours.
    rows_with_days = [row for row in summary_rows if row['total_days'] > 0]
    show_empty_agents = request.GET.get('show_all') == '1'
    display_rows = summary_rows if show_empty_agents else (rows_with_days or summary_rows[:0])
    agents_with_days = len(rows_with_days)
    total_entries = sum(len(row['entries']) for row in summary_rows)
    hidden_empty_count = max(0, len(summary_rows) - len(rows_with_days))

    # Si la période filtrée est vide mais qu’il y a des saisies sur l’année, le signaler.
    year_hint_total = None
    year_hint_label = None
    if grand_total == 0 and period_key != 'year':
        _year_key, year_start, year_end, year_label = parse_overtime_period('year', anchor)
        _, year_total = build_overtime_summary(visible_users, year_start, year_end)
        if year_total > 0:
            year_hint_total = year_total
            year_hint_label = year_label

    return {
        'period_key': period_key,
        'period_label': period_label,
        'period_start': start.isoformat(),
        'period_end': end.isoformat(),
        'anchor_date': anchor.isoformat(),
        'summary_rows': display_rows,
        'summary_rows_all_count': len(summary_rows),
        'grand_total': grand_total,
        'grand_total_label': format_days_label(grand_total),
        'agents_with_days': agents_with_days,
        'total_entries': total_entries,
        'hidden_empty_count': hidden_empty_count,
        'show_empty_agents': show_empty_agents,
        'year_hint_total': year_hint_total,
        'year_hint_label': year_hint_label,
        'year_hint_total_label': format_days_label(year_hint_total) if year_hint_total is not None else '',
        'visible_users': visible_users,
        'all_agents': list(User.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username')),
        'selected_agent': selected_agent,
        'selected_agent_id': str(selected_agent.id) if selected_agent else '',
        'can_manage_overtime': can_manage_overtime(request.user),
        'can_view_all_overtime': can_view_all_overtime(request.user),
        'source_choices': OvertimeDayEntry.SOURCE_CHOICES,
        'mw_charts': _overtime_charts(rows_with_days if rows_with_days else summary_rows),
    }


def _overtime_charts(summary_rows):
    from reports.chart_data import (
        build_overtime_by_agent_chart,
        build_overtime_monthly_chart,
        pack_charts,
    )

    return pack_charts(
        build_overtime_by_agent_chart(summary_rows),
        build_overtime_monthly_chart(summary_rows),
    )


@login_required(login_url='login')
def overtime_dashboard(request):
    """Heures supplémentaires — jours prestés hors horaires (saisie DT + consultation équipe)."""
    from datetime import datetime
    from .models import OvertimeDayEntry

    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        redirect_url = request.get_full_path() or 'overtime_dashboard'

        if action in {'add_entry', 'update_entry'} and not can_manage_overtime(request.user):
            messages.error(request, 'Seuls le DT et l’adjoint DT peuvent saisir des jours supplémentaires.')
            return redirect(redirect_url)

        if action == 'add_entry':
            try:
                agent = User.objects.get(pk=int(request.POST.get('user_id', '0')), is_active=True)
            except (TypeError, ValueError, User.DoesNotExist):
                messages.error(request, 'Agent invalide.')
                return redirect(redirect_url)
            work_date_raw = request.POST.get('work_date', '').strip()
            try:
                work_date = datetime.strptime(work_date_raw, '%Y-%m-%d').date()
            except ValueError:
                messages.error(request, 'Date invalide.')
                return redirect(redirect_url)
            days = _parse_decimal_days(request.POST.get('days'))
            if days is None:
                messages.error(request, 'Nombre de jours invalide (ex. 1 ou 0,5).')
                return redirect(redirect_url)
            notes = request.POST.get('notes', '').strip()
            entry, created = OvertimeDayEntry.objects.update_or_create(
                user=agent,
                work_date=work_date,
                defaults={
                    'days': days,
                    'notes': notes,
                    'source': 'manual',
                    'created_by': request.user,
                },
            )
            verb = 'ajoutée' if created else 'mise à jour'
            messages.success(
                request,
                f'{days} jour(s) sup. {verb} pour {agent.get_labeled_name()} '
                f'({work_date.strftime("%d/%m/%Y")}).',
            )
            return redirect(redirect_url)

        if action == 'delete_entry':
            if not can_manage_overtime(request.user):
                messages.error(request, 'Action non autorisée.')
                return redirect(redirect_url)
            entry = OvertimeDayEntry.objects.filter(id=request.POST.get('entry_id')).first()
            if not entry:
                messages.error(request, 'Ligne introuvable.')
                return redirect(redirect_url)
            label = f'{entry.user.get_display_name()} · {entry.work_date.strftime("%d/%m/%Y")}'
            entry.delete()
            messages.success(request, f'Ligne supprimée : {label}.')
            return redirect(redirect_url)

    context = _overtime_context(request)
    return render(request, 'presence_overtime.html', context)


@login_required(login_url='login')
def overtime_export_pdf(request):
    from datetime import datetime
    from django.http import HttpResponse
    from django.urls import reverse
    from .overtime import build_overtime_summary
    from .pdf import build_overtime_pdf

    context = _overtime_context(request)
    if can_view_all_overtime(request.user):
        agent = context.get('selected_agent')
        if not agent:
            messages.error(
                request,
                'Sélectionnez un collaborateur puis cliquez sur « Appliquer » avant d’exporter le PDF.',
            )
            query = f"?period={context['period_key']}&date={context['anchor_date']}"
            return redirect(reverse('overtime_dashboard') + query)
    else:
        agent = request.user

    summary_row = next((row for row in context['summary_rows'] if row['user'].id == agent.id), None)
    if not summary_row:
        start = datetime.strptime(context['period_start'], '%Y-%m-%d').date()
        end = datetime.strptime(context['period_end'], '%Y-%m-%d').date()
        rows, _ = build_overtime_summary([agent], start, end)
        summary_row = rows[0]

    pdf_bytes = build_overtime_pdf(
        agent=agent,
        period_label=context['period_label'],
        start=datetime.strptime(context['period_start'], '%Y-%m-%d').date(),
        end=datetime.strptime(context['period_end'], '%Y-%m-%d').date(),
        summary_row=summary_row,
    )
    filename = f'heures_sup_{agent.username}_{context["period_key"]}_{context["anchor_date"]}.pdf'
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required(login_url='login')
def overtime_export_csv(request):
    import csv
    from django.http import HttpResponse

    context = _overtime_context(request)
    filename = f'heures_sup_{context["period_key"]}_{context["anchor_date"]}.csv'
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['Période', context['period_label']])
    writer.writerow(['Du', context['period_start'], 'Au', context['period_end']])
    writer.writerow([])
    writer.writerow(['Agent', 'Rôle', 'Total jours'])
    for row in context['summary_rows']:
        writer.writerow([
            row['user'].get_labeled_name(),
            row['user'].get_title_label(),
            str(row['total_days']).replace('.', ','),
        ])
    writer.writerow([])
    writer.writerow(['Agent', 'Date', 'Jours', 'Origine', 'Notes', 'Saisi par'])
    for row in context['summary_rows']:
        for entry in row['entries']:
            writer.writerow([
                row['user'].get_display_name(),
                entry.work_date.isoformat(),
                str(entry.days).replace('.', ','),
                entry.get_source_display(),
                entry.notes,
                entry.created_by.get_display_name() if entry.created_by_id else '',
            ])
    return response


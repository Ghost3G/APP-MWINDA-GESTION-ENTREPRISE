"""Validation double des tâches projet : agent + DT/Assistant."""

from django.utils import timezone

from users.permissions import can_manage_projects


def mark_agent_done(task, user):
    """L’agent (ou DT/Ass à sa place) marque la tâche comme faite."""
    if not (can_manage_projects(user) or task.assigned_to_id == user.id):
        return False, "Vous ne pouvez pas marquer cette tâche."

    now = timezone.now()
    task.agent_done = True
    task.agent_done_at = now
    task.agent_done_by = user
    if task.status == 'pending':
        task.status = 'in_progress'
        if not task.started_at:
            task.started_at = now
    task.save(update_fields=[
        'agent_done', 'agent_done_at', 'agent_done_by', 'status', 'started_at', 'updated_at',
    ])
    return True, f'« {task.title} » marquée faite — en attente validation DT.'


def mark_dt_validated(task, user):
    """DT / Assistant valide la tâche (après marquage agent, ou complète à sa place)."""
    if not can_manage_projects(user):
        return False, "Seuls le DT et son Assistant peuvent valider."

    now = timezone.now()
    if not task.agent_done:
        task.agent_done = True
        task.agent_done_at = now
        task.agent_done_by = user
    task.dt_validated = True
    task.dt_validated_at = now
    task.dt_validated_by = user
    task.status = 'done'
    task.completed_at = now
    task.save(update_fields=[
        'agent_done', 'agent_done_at', 'agent_done_by',
        'dt_validated', 'dt_validated_at', 'dt_validated_by',
        'status', 'completed_at', 'updated_at',
    ])
    return True, f'« {task.title} » validée par le DT.'


def reset_task_validation(task, user):
    """Remet une tâche en à faire (DT/Ass uniquement)."""
    if not can_manage_projects(user):
        return False, "Seuls le DT et son Assistant peuvent réouvrir."

    task.agent_done = False
    task.agent_done_at = None
    task.agent_done_by = None
    task.dt_validated = False
    task.dt_validated_at = None
    task.dt_validated_by = None
    task.status = 'pending'
    task.completed_at = None
    task.save(update_fields=[
        'agent_done', 'agent_done_at', 'agent_done_by',
        'dt_validated', 'dt_validated_at', 'dt_validated_by',
        'status', 'completed_at', 'updated_at',
    ])
    return True, f'« {task.title} » réouverte.'

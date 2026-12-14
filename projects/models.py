from django.db import models
from django.conf import settings

from .branches import TECH_BRANCH_CHOICES, get_branch_label, normalize_branch


def stored_image_url(image_field):
    """URL publique d’une image (Cloudinary ou fichier local)."""
    try:
        if not image_field:
            return ''
        name = (getattr(image_field, 'name', None) or '').strip()
        if not name:
            return ''
        if name.startswith('http://') or name.startswith('https://'):
            return name
        try:
            import os
            import cloudinary
            from django.conf import settings as django_settings
            if getattr(django_settings, 'CLOUDINARY_STORAGE', None) or os.environ.get('CLOUDINARY_URL'):
                return cloudinary.CloudinaryResource(
                    name,
                    resource_type='image',
                ).build_url(secure=True)
        except Exception:
            pass
        return image_field.url
    except Exception:
        return ''

# Create your models here.

class Project(models.Model):

    STATUS_CHOICES = (
        ('pending', 'En attente'),
        ('awaiting_paint', 'En attente de peinture'),
        ('awaiting_pose', 'En attente de la pose'),
        ('progress', 'En cours'),
        ('urgent', 'Urgence'),
        ('awaiting_delivery', 'En attente de livraison'),
        ('done', 'Terminé'),
    )

    name = models.CharField(max_length=200)
    description = models.TextField()
    start_date = models.DateField()
    end_date = models.DateField()

    status = models.CharField(max_length=20, choices=STATUS_CHOICES)

    branch = models.CharField(
        max_length=50,
        choices=TECH_BRANCH_CHOICES,
        default='metal_design',
    )

    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='managed_projects'
    )

    technical_director = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='technical_director_projects',
        blank=True,
        null=True,
    )

    commercial_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='commercial_projects',
        blank=True,
        null=True,
    )

    client = models.ForeignKey(
        'reports.FinanceClient',
        on_delete=models.SET_NULL,
        related_name='projects',
        blank=True,
        null=True,
        verbose_name='Client CRM',
    )

    contract_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='Montant total du projet ($)',
        help_text='Montant contrat / devis accepté pour ce projet.',
    )

    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='projects'
    )

    cover_image = models.ImageField(
        upload_to='project_covers/',
        blank=True,
        null=True,
        verbose_name='Photo du projet',
    )

    # Accueil : jusqu'à 3 projets mis en avant (contrôle directeur)
    show_on_home = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name='Afficher sur l’Accueil',
    )
    home_order = models.PositiveSmallIntegerField(
        default=0,
        help_text='Position sur l’Accueil (1 à 3). 0 = non affiché.',
    )

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    in_distress = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name='En souffrance',
    )
    distress_reason = models.TextField(
        blank=True,
        default='',
        verbose_name='Pourquoi en souffrance',
    )
    distress_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='distress_marks',
        blank=True,
        null=True,
    )
    distress_updated_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ('created_at', 'id')

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.status == 'done' and (self.in_distress or self.distress_reason):
            self.in_distress = False
            self.distress_reason = ''
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = list(set(update_fields) | {'in_distress', 'distress_reason'})
        super().save(*args, **kwargs)

    @property
    def cover_url(self):
        return stored_image_url(self.cover_image)

    def get_branch_display_label(self):
        return get_branch_label(self.branch)

    def get_deadline_week_warning(self):
        """Étiquette d’échéance projet : orange avant, rouge une fois dépassée."""
        if self.status == 'done' or not self.end_date:
            return None
        from django.utils import timezone
        days_left = (self.end_date - timezone.localdate()).days
        if days_left < 0:
            overdue = abs(days_left)
            label = (
                f'Échéance dépassée de {overdue} j'
                if overdue > 1
                else 'Échéance dépassée d’1 j'
            )
            level = 'overdue'
        elif days_left == 0:
            label = 'Échéance aujourd’hui'
            level = 'soon'
        elif days_left == 1:
            label = 'Échéance demain'
            level = 'soon'
        else:
            label = f'Échéance dans {days_left} j'
            level = 'soon'
        return {
            'days_left': days_left,
            'label': label,
            'level': level,
            'end_date': self.end_date,
        }

    def get_stakeholders(self):
        users = list(self.members.all())
        for user in (self.manager, self.technical_director, self.commercial_agent):
            if user and user not in users:
                users.insert(0, user)
        return users

    def checklist_progress(self):
        from .checklist import project_checklist_stats

        stats = project_checklist_stats(self)
        return {
            'done': stats['done'],
            'total': stats['total'],
            'percent': stats['percent'],
            'complete': stats['complete'],
        }

    def task_progress_summary(self):
        """Progression des tâches manuelles (validation double agent + DT)."""
        tasks = list(self.tasks.all())
        total = len(tasks)
        validated = [t for t in tasks if t.dt_validated]
        awaiting = [t for t in tasks if t.agent_done and not t.dt_validated]
        todo = [t for t in tasks if not t.agent_done]
        percent = int(round((len(validated) * 100) / total)) if total else 0

        by_person = {}
        for task in tasks:
            key = task.assigned_to_id
            if key not in by_person:
                by_person[key] = {
                    'user': task.assigned_to,
                    'total': 0,
                    'validated': 0,
                    'awaiting': 0,
                    'todo': 0,
                }
            row = by_person[key]
            row['total'] += 1
            if task.dt_validated:
                row['validated'] += 1
            elif task.agent_done:
                row['awaiting'] += 1
            else:
                row['todo'] += 1

        people = sorted(
            by_person.values(),
            key=lambda r: (-r['validated'], r['user'].get_display_name().lower()),
        )
        return {
            'total': total,
            'validated': len(validated),
            'awaiting': len(awaiting),
            'todo': len(todo),
            'percent': percent,
            'complete': total > 0 and len(validated) == total,
            'people': people,
            'remaining_titles': [t.title for t in todo[:6]],
        }


class ProjectChecklistItem(models.Model):
    """Étape de production du projet (modèle fixe par branche)."""

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='checklist_items',
    )
    key = models.CharField(max_length=80)
    label = models.CharField(max_length=160)
    order = models.PositiveSmallIntegerField(default=0)
    is_done = models.BooleanField(default=False)
    completed_at = models.DateTimeField(blank=True, null=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='completed_project_checklist_items',
        blank=True,
        null=True,
    )

    class Meta:
        ordering = ('order', 'id')
        unique_together = (('project', 'key'),)

    def __str__(self):
        return f'{self.project_id}: {self.label}'


class ProjectPhoto(models.Model):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='photos',
    )
    image = models.ImageField(upload_to='project_photos/%Y/%m/', verbose_name='Photo')
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='project_photos',
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('created_at', 'id')

    def __str__(self):
        return f'Photo {self.pk} — {self.project_id}'

    @property
    def image_url(self):
        return stored_image_url(self.image)


class AgentTimeEntry(models.Model):
    ENTRY_TYPE_CHOICES = (
        ('work', 'Travail'),
        ('pause', 'Pause'),
        ('task', 'Tâche'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='time_entries'
    )
    entry_type = models.CharField(max_length=10, choices=ENTRY_TYPE_CHOICES)
    task_label = models.CharField(max_length=255, blank=True)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(blank=True, null=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-started_at',)

    def __str__(self):
        suffix = f" - {self.task_label}" if self.task_label else ""
        return f"{self.user.username} | {self.entry_type}{suffix}"


class ProjectAssignmentNotification(models.Model):
    TYPE_ASSIGNMENT = 'assignment'
    TYPE_DELIVERY = 'delivery'
    TYPE_CHOICES = (
        (TYPE_ASSIGNMENT, 'Affectation'),
        (TYPE_DELIVERY, 'Livraison'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='project_assignment_notifications',
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='assignment_notifications',
    )
    notification_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default=TYPE_ASSIGNMENT,
        db_index=True,
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'project', 'notification_type')
        ordering = ('-created_at',)

    def __str__(self):
        return f"{self.user.username} · {self.notification_type} · {self.project.name}"


class TaskAssignmentNotification(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='task_assignment_notifications',
    )
    task = models.ForeignKey(
        'ProjectTask',
        on_delete=models.CASCADE,
        related_name='assignment_notifications',
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'task')
        ordering = ('-created_at',)

    def __str__(self):
        return f"{self.user.username} assigned to task {self.task_id}"


class ProjectTask(models.Model):
    STATUS_CHOICES = (
        ('pending', 'À faire'),
        ('in_progress', 'En cours'),
        ('done', 'Terminé'),
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='tasks',
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='project_tasks',
    )
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='task_collaborations',
        blank=True,
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    department = models.CharField(max_length=50)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    due_date = models.DateField(blank=True, null=True)
    order = models.PositiveSmallIntegerField(default=0)
    started_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    # Validation double : agent concerné + DT / Assistant
    agent_done = models.BooleanField(default=False, db_index=True)
    agent_done_at = models.DateTimeField(blank=True, null=True)
    agent_done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='agent_completed_tasks',
        blank=True,
        null=True,
    )
    dt_validated = models.BooleanField(default=False, db_index=True)
    dt_validated_at = models.DateTimeField(blank=True, null=True)
    dt_validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='dt_validated_tasks',
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    labels = models.ManyToManyField('TaskLabel', blank=True, related_name='tasks')

    class Meta:
        ordering = ('project_id', 'order', 'id')
        indexes = [
            models.Index(fields=['assigned_to', 'status']),
            models.Index(fields=['department', 'status']),
        ]

    def __str__(self):
        return f"{self.title} ({self.get_status_display()}) - {self.assigned_to.username}"

    def get_department_display_label(self):
        return get_branch_label(self.department)

    def all_members(self):
        member_ids = set(self.members.values_list('id', flat=True))
        member_ids.add(self.assigned_to_id)
        return member_ids

    @property
    def is_fully_validated(self):
        return bool(self.agent_done and self.dt_validated)

    @property
    def validation_label(self):
        if self.is_fully_validated:
            return 'Validée'
        if self.agent_done:
            return 'En attente DT'
        return 'À faire'


class TaskLabel(models.Model):
    name = models.CharField(max_length=40, unique=True)
    color = models.CharField(max_length=7, default='#fde047')

    class Meta:
        ordering = ('name',)

    def __str__(self):
        return self.name


class TaskComment(models.Model):
    task = models.ForeignKey(ProjectTask, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('created_at',)

    def __str__(self):
        return f"Commentaire sur {self.task.title} par {self.author.username}"


class TaskChecklist(models.Model):
    task = models.ForeignKey(ProjectTask, on_delete=models.CASCADE, related_name='checklists')
    title = models.CharField(max_length=120, default='Liste de contrôle')
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ('order', 'id')

    def __str__(self):
        return self.title


class TaskChecklistItem(models.Model):
    checklist = models.ForeignKey(TaskChecklist, on_delete=models.CASCADE, related_name='items')
    text = models.CharField(max_length=255)
    is_done = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ('order', 'id')

    def __str__(self):
        return self.text


class TaskAttachment(models.Model):
    task = models.ForeignKey(ProjectTask, on_delete=models.CASCADE, related_name='attachments')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    file = models.FileField(upload_to='task_attachments/%Y/%m/')
    original_name = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return self.original_name or self.file.name

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('projects', '0021_project_checklist_item'),
    ]

    operations = [
        migrations.AddField(
            model_name='projecttask',
            name='agent_done',
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name='projecttask',
            name='agent_done_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='projecttask',
            name='agent_done_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='agent_completed_tasks',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name='projecttask',
            name='dt_validated',
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name='projecttask',
            name='dt_validated_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='projecttask',
            name='dt_validated_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='dt_validated_tasks',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]

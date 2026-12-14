from django.db import migrations, models


EXPLICIT_PROFILES = {
    'commercial',
    'finance',
    'logistique',
    'metal_design',
    'wood_design',
    'branding',
    'signaletique',
    'gravure',
    'design_rd_innovation',
}


def forwards_remove_auto(apps, schema_editor):
    User = apps.get_model('users', 'User')
    for user in User.objects.all().iterator():
        current = (getattr(user, 'competency_profile', '') or '').strip().lower()
        if current in EXPLICIT_PROFILES:
            continue
        org = (getattr(user, 'org_group', '') or '').strip().lower()
        if org in {'commercial', 'finance', 'logistique'}:
            user.competency_profile = org
        else:
            direction = (getattr(user, 'direction', '') or '').strip().lower()
            user.competency_profile = direction if direction in EXPLICIT_PROFILES else 'metal_design'
        user.save(update_fields=['competency_profile'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0018_user_capability_flags_leave_quota'),
    ]

    operations = [
        migrations.RunPython(forwards_remove_auto, noop_reverse),
        migrations.AlterField(
            model_name='user',
            name='competency_profile',
            field=models.CharField(
                choices=[
                    ('commercial', 'Commercial'),
                    ('finance', 'Finance'),
                    ('logistique', 'Logistique'),
                    ('metal_design', 'Metal Design'),
                    ('wood_design', 'Wood Design'),
                    ('branding', 'Design Graphique / Branding'),
                    ('signaletique', 'Signalétique'),
                    ('gravure', 'Gravure'),
                    ('design_rd_innovation', 'R&D / Innovation'),
                ],
                default='metal_design',
                help_text='Profil défini manuellement (plus de déduction automatique).',
                max_length=40,
                verbose_name='profil métier',
            ),
        ),
    ]

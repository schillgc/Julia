"""Restore persisted city/state fields used by the Hires job detail page."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("Analyst", "0004_alter_job_slug_default"),
    ]

    operations = [
        migrations.AddField(
            model_name="job",
            name="job_site_city",
            field=models.CharField(
                blank=True,
                default="",
                max_length=50,
                verbose_name="Job Site City",
            ),
        ),
        migrations.AddField(
            model_name="job",
            name="job_site_state",
            field=models.CharField(
                blank=True,
                default="",
                max_length=2,
                verbose_name="Job Site State",
            ),
        ),
    ]
}

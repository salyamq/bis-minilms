from django.db import migrations, models


class Migration(migrations.Migration):
    """15-week courses: midterm/endterm lessons and equal points for every weekly lesson."""

    dependencies = [
        ("attendance", "0008_manager_fluorographycertificate_newspost"),
    ]

    operations = [
        migrations.AddField(
            model_name="lesson",
            name="kind",
            field=models.CharField(
                choices=[("lesson", "Lesson"), ("midterm", "Midterm"), ("endterm", "Endterm")],
                default="lesson",
                max_length=10,
            ),
        ),
        migrations.AddConstraint(
            model_name="lesson",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind__in", ["lesson", "midterm", "endterm"])),
                name="valid_lesson_kind",
            ),
        ),
        # The second midterm becomes the weekly lesson budget, so saved plans still total 100.
        migrations.RemoveConstraint(
            model_name="coursegradingplan",
            name="course_grading_plan_totals_100",
        ),
        migrations.RenameField(
            model_name="coursegradingplan",
            old_name="midterm_two",
            new_name="lessons",
        ),
        migrations.AlterField(
            model_name="coursegradingplan",
            name="lessons",
            field=models.PositiveSmallIntegerField(),
        ),
        migrations.AddConstraint(
            model_name="coursegradingplan",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    midterm_one__gt=0, final_exam__gt=0,
                    midterm_one=100 - models.F("lessons") - models.F("assignments")
                    - models.F("final_exam") - models.F("videos"),
                ),
                name="course_grading_plan_totals_100",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="enrollment",
            name="valid_semester_component_scores",
        ),
        migrations.RemoveField(
            model_name="enrollment",
            name="midterm_two_score",
        ),
        migrations.AddConstraint(
            model_name="enrollment",
            constraint=models.CheckConstraint(
                condition=models.Q(midterm_one_score__lte=100, final_exam_score__lte=100),
                name="valid_semester_component_scores",
            ),
        ),
    ]

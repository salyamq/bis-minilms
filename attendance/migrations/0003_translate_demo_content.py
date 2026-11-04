from django.db import migrations


def translate_demo(apps, schema_editor):
    """Translate known demo values only; leave customized content and marks alone."""
    alias = schema_editor.connection.alias
    Teacher = apps.get_model("attendance", "Teacher")
    Student = apps.get_model("attendance", "Student")
    Course = apps.get_model("attendance", "Course")
    Lesson = apps.get_model("attendance", "Lesson")
    Teacher.objects.using(alias).filter(
        user__username="teacher", email="teacher@example.com", full_name="Алия Сейтова",
    ).update(full_name="Aliya Seitova")
    for username, old, new in [
        ("student", "Айгерим Сарсенова", "Aigerim Sarsenova"),
        ("student2", "Диас Касымов", "Dias Kasymov"),
        ("student3", "Мадина Турсунова", "Madina Tursunova"),
        ("student4", "Арман Беков", "Arman Bekov"),
    ]:
        Student.objects.using(alias).filter(
            user__username=username, email=f"{username}@example.com", full_name=old,
        ).update(full_name=new)
    for code, old, new in [
        ("BIS101", "Основы информационных систем", "Information Systems"),
        ("DB102", "Базы данных", "Databases"),
    ]:
        demo_courses = Course.objects.using(alias).filter(
            course_code=code, teacher__user__username="teacher", teacher__email="teacher@example.com",
        )
        demo_courses.filter(course_title=old).update(course_title=new)
        demo_courses.filter(semester="Осень 2026").update(semester="Fall 2026")
        for original, translated in [
            ("Введение в курс", "Introduction to the course"),
            ("Модели данных и связи", "Data models and relationships"),
            ("Практическое занятие", "Practical workshop"),
        ]:
            Lesson.objects.using(alias).filter(course__in=demo_courses, topic=original).update(topic=translated)


class Migration(migrations.Migration):
    dependencies = [("attendance", "0002_check_in_windows_and_english")]
    operations = [migrations.RunPython(translate_demo, migrations.RunPython.noop)]

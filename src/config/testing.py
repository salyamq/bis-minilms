from pathlib import Path

from django.test.runner import DiscoverRunner


class ProjectTestRunner(DiscoverRunner):
    def build_suite(self, test_labels=None, **kwargs):
        attendance_path = str(Path(__file__).resolve().parents[1] / "attendance")
        labels = [attendance_path if label == "attendance" else label for label in (test_labels or ["attendance"])]
        return super().build_suite(labels, **kwargs)

"""Erros documentados pelo resultado ou pela sua anotação mais recente."""
from .models import normalize_path


def exam_errors(results, records, day):
    notes = {
        row['exam_key']: row for row in records
        if row.get('kind') == 'mock.errors' and row.get('created_day', '0001-01-01') <= day
    }
    latest = {row['exam_key']: row for row in results}
    for key, row in latest.items():
        exam = row['exam']
        if row.get('action', 'save') != 'save' or exam['day'] > day:
            continue
        errors = {}
        if exam['correct'] < exam['questions']:
            errors = {
                tuple(normalize_path(topic['path'])): topic['questions'] - topic['correct']
                for topic in exam.get('topics', []) if topic['questions'] > topic['correct']
            }
            if exam.get('review') is not None:
                recorded=exam['review']
                if recorded.get('errors'):
                    errors={} if recorded.get('needs_check') else {
                        tuple(normalize_path(row['path'])):row['errors'] for row in recorded['errors']}
            note = notes.get(key)
            if note and note.get('exam_version') == row['version']:
                errors = {tuple(normalize_path(topic['path'])): topic['errors'] for topic in note['errors']}
        yield exam, errors

# -*- coding: utf-8 -*-
"""Двухкаталоговое хранилище заданий: примеры (только чтение, git) и пользовательские."""

import os
import re
import unicodedata

from .. import paths
from . import jobfile

ENV_VAR = 'BOARDCAM_JOBS_DIR'
DEFAULT_USER_DIR = os.path.join('~', 'boardcam-data', 'jobs')


def user_jobs_dir(environ=None):
    if environ is None:
        environ = os.environ
    data = environ.get(paths.ENV_VAR)
    default = os.path.join(data, 'jobs') if data else DEFAULT_USER_DIR
    return os.path.abspath(os.path.expanduser(environ.get(ENV_VAR) or default))


def user_art_dir(jobs_dir=None):
    """Папка загруженных рисунков (SVG, DXF): рядом с папкой заданий."""
    return os.path.join(os.path.dirname(os.path.abspath(jobs_dir or user_jobs_dir())), 'artwork')


def save_artwork(name, data, art_dir):
    """Сохраняет рисунок и возвращает имя файла.

    Занятое другим содержимым имя получает номер: на старый файл ссылаются задания."""
    stem, ext = os.path.splitext(unicodedata.normalize('NFC', os.path.basename(name.replace('\\', '/'))))
    stem = re.sub(r'[^\w.\-]+', '_', stem).strip('._-')[:80] or 'art'
    os.makedirs(art_dir, exist_ok=True)
    n = 1
    while True:
        fn = stem + ('' if n == 1 else '-%d' % n) + ext.lower()
        path = os.path.join(art_dir, fn)
        if not os.path.exists(path):
            tmp = path + '.tmp'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, path)
            return fn
        with open(path, 'rb') as f:
            if f.read() == data:
                return fn
        n += 1


class ExampleReadOnly(jobfile.JobError):
    def __init__(self, name):
        super().__init__('errors.job.example_readonly', {'name': name})


class JobDirs:
    def __init__(self, examples_dir, user_dir):
        self.examples = os.path.abspath(examples_dir)
        self.user = os.path.abspath(user_dir)

    def dirs(self):
        return [self.user, self.examples]

    def find(self, name):
        name = jobfile.job_name(name)
        if name is None:
            return None
        user_path = os.path.join(self.user, name + '.json')
        if os.path.isfile(user_path):
            return user_path
        example_path = os.path.join(self.examples, name + '.json')
        if os.path.isfile(example_path):
            return example_path
        return None

    def source(self, name):
        name = jobfile.job_name(name)
        if name is None:
            return None
        user_path = os.path.join(self.user, name + '.json')
        if os.path.isfile(user_path):
            return 'user'
        example_path = os.path.join(self.examples, name + '.json')
        if os.path.isfile(example_path):
            return 'example'
        return None

    def list(self):
        merged = {}
        # Сначала примеры, затем пользовательские (перекрывают)
        for job in jobfile.list_jobs(self.examples):
            copy = dict(job)
            copy['source'] = 'example'
            merged[copy['name']] = copy
        for job in jobfile.list_jobs(self.user):
            copy = dict(job)
            copy['source'] = 'user'
            merged[copy['name']] = copy
        return [merged[name] for name in sorted(merged)]

    def load(self, name):
        path = self.find(name)
        if path is None:
            raise jobfile.JobError('errors.job.not_found', {'name': name})
        return jobfile.load_job(path)

    def save(self, job):
        os.makedirs(self.user, exist_ok=True)
        return jobfile.save_job(job, self.user)

    def delete(self, name):
        name = jobfile.job_name(name)
        if name is None:
            return False
        user_path = os.path.join(self.user, name + '.json')
        if os.path.isfile(user_path):
            os.remove(user_path)
            return True
        example_path = os.path.join(self.examples, name + '.json')
        if os.path.isfile(example_path):
            raise ExampleReadOnly(name)
        return False

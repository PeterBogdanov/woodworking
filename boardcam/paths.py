# -*- coding: utf-8 -*-
"""Where the application reads its own files and where it writes.

root       application files: ui/, shapes/, data/, jobs/ (examples). Read-only in an installed copy.
data root  everything written at run time: out/, shapes/, data/. Set by BOARDCAM_DATA_DIR.

Without the variable both are the same directory, so a git checkout works in place.
With it a file in the data root takes precedence over the shipped file of the same name.
"""

import os
import shutil

ENV_VAR = "BOARDCAM_DATA_DIR"


def data_root(root):
    d = os.environ.get(ENV_VAR)
    return os.path.abspath(os.path.expanduser(d)) if d else root


def out_dir(root):
    return os.path.join(data_root(root), "out")


def shapes_dir(root):
    """Directory new and edited shapes are written to."""
    return os.path.join(data_root(root), "shapes")


def library_dirs(root):
    """-> (shipped data directory, directory of edited files or None when it is the same one)."""
    shipped, user = os.path.join(root, "data"), os.path.join(data_root(root), "data")
    return shipped, (user if user != shipped else None)


def shape_file(root, name):
    """Path of shapes/<name>.scad: the user's file if there is one, else the shipped one (may not exist)."""
    user = os.path.join(shapes_dir(root), name + ".scad")
    return user if os.path.isfile(user) else os.path.join(root, "shapes", name + ".scad")


def shape_names(root):
    names = set()
    for d in (os.path.join(root, "shapes"), shapes_dir(root)):
        if os.path.isdir(d):
            names.update(fn[:-5] for fn in os.listdir(d) if fn.endswith(".scad"))
    return sorted(names)


def editable_shape(root, name):
    """Path of a shape that may be edited: a shipped shape is copied with its presets to the data root first."""
    src = shape_file(root, name)
    dst = os.path.join(shapes_dir(root), name + ".scad")
    if src != dst and os.path.isfile(src):
        os.makedirs(shapes_dir(root), exist_ok=True)
        presets = src[:-5] + ".json"
        if os.path.isfile(presets):
            shutil.copyfile(presets, dst[:-5] + ".json")
        shutil.copyfile(src, dst)
    return dst

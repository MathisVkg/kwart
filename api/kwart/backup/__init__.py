"""Encrypted backups (spec 6.1): made every night, copied to the NAS, and restored every week to check them."""

# For the log and for `restore`. The interface has its own texts, in the translation files, under the same keys.
WORDS = {
    "database": "The database can't be reached, or it stopped during the backup.",
    "disk": "The backup folder of this machine is missing or can't be written.",
    "disk_full": "The disk of this machine is full.",
    "nas_missing": "The NAS folder isn't there: the NAS is off, not mounted, or the marker file is missing.",
    "nas_lost": "The connection to the NAS broke during the copy.",
    "nas_full": "The NAS is full, or its folder reached its limit.",
    "nas_denied": "The NAS refused to write: check the rights of its account.",
    "nas_differs": "What the NAS gave back isn't what was sent.",
    "nas_empty": "There is no copy on the NAS.",
    "missed": "This copy never reached the NAS, and is no longer on this machine.",
    "other_key": "This copy was made with another backup_key.",
    "damaged": "This copy is damaged or incomplete.",
    "restoring": "The copy could be read, but PostgreSQL couldn't restore it.",
    "rows": "The restored copy doesn't have the same number of rows as the original.",
    "field_key": "The field_key here isn't the one this copy was made with, so its names couldn't be read.",
    "hash_key": "The hash_key here isn't the one this copy was made with, so duplicates wouldn't be found.",
    "newer": "This copy comes from a newer version of Kwart. Update Kwart first.",
    "interrupted": "It was interrupted by a restart.",
    "unexpected": "Something unexpected went wrong.",
}


class BackupError(Exception):
    """One of WORDS. It never holds a value, a name or a key."""

    def __init__(self, key: str):
        super().__init__(WORDS[key])
        self.key = key

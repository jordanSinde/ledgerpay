import logging
import re


class RedactLookup(logging.Filter):
    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(
                re.sub(r"(/api/v1/beneficiaries/lookup/)\?[^\s]*", r"\1", arg)
                if isinstance(arg, str)
                else arg
                for arg in record.args
            )
        return True

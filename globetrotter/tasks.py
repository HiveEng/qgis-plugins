import traceback

from qgis.core import QgsTask

_CAN_CANCEL = getattr(QgsTask, "CanCancel", None) or QgsTask.Flag.CanCancel


class FuncTask(QgsTask):
    """Runs fn(task) on a worker thread, then done(ok, result, error_text) on the main thread."""

    def __init__(self, description, fn, done):
        super().__init__(description, _CAN_CANCEL)
        self.fn, self.done = fn, done
        self.result, self.error = None, None

    def run(self):
        try:
            self.result = self.fn(self)
            return not self.isCanceled()
        except Exception:
            self.error = traceback.format_exc()
            return False

    def finished(self, ok):
        self.done(ok, self.result, self.error)

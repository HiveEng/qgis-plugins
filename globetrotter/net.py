"""HTTP through QGIS's own network stack, so proxy and auth settings in QGIS are respected.
Safe to call from QgsTask worker threads."""
import json

from qgis.core import QgsBlockingNetworkRequest
from qgis.PyQt.QtCore import QByteArray, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

USER_AGENT = b"QGIS-GlobeTrotter/1.0"


def _enum_int(v):
    return getattr(v, "value", v)


class QgisHttp:
    def __init__(self, feedback=None):
        self.feedback = feedback

    def _request(self, url):
        r = QNetworkRequest(QUrl(url))
        r.setRawHeader(b"Accept", b"application/geo+json, application/json")
        r.setRawHeader(b"Content-Type", b"application/json")
        r.setRawHeader(b"User-Agent", USER_AGENT)
        return r

    def _finish(self, blocker, err, url):
        if _enum_int(err) != 0:
            raise RuntimeError(f"{blocker.errorMessage() or 'network error'} ({url})")
        data = bytes(blocker.reply().content())
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError:
            raise RuntimeError(f"Not JSON from {url}: {data[:200]!r}")

    def get_json(self, url):
        b = QgsBlockingNetworkRequest()
        err = b.get(self._request(url), True, self.feedback)
        return self._finish(b, err, url)

    def get_text(self, url, accept=None):
        b = QgsBlockingNetworkRequest()
        r = self._request(url)
        if accept:
            r.setRawHeader(b"Accept", accept.encode())
        err = b.get(r, True, self.feedback)
        if _enum_int(err) != 0:
            raise RuntimeError(f"{b.errorMessage() or 'network error'} ({url})")
        return bytes(b.reply().content()).decode("utf-8", "replace")

    def post_json(self, url, body):
        b = QgsBlockingNetworkRequest()
        err = b.post(self._request(url), QByteArray(json.dumps(body).encode("utf-8")), True, self.feedback)
        return self._finish(b, err, url)


def qt_map(fn, jobs, workers=8):
    """Run fn(job) for each job on Qt worker threads (QThreadPool), yielding (job, result, error) as each
    finishes. Qt threads are needed so QGIS's network timeouts work, unlike plain Python threads."""
    import queue

    from qgis.PyQt.QtCore import QRunnable, QThreadPool

    class _Run(QRunnable):
        def __init__(self, job, q):
            super().__init__()
            self.job, self.q = job, q
            self.setAutoDelete(True)

        def run(self):
            try:
                self.q.put((self.job, fn(self.job), None))
            except Exception as e:  # reported to the caller, never raised in the pool
                self.q.put((self.job, None, e))

    pool = QThreadPool()
    pool.setMaxThreadCount(max(1, workers))
    q = queue.Queue()
    for j in jobs:
        pool.start(_Run(j, q))
    try:
        for _ in jobs:
            yield q.get()
    finally:
        pool.waitForDone()

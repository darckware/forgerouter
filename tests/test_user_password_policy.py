from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app import main as app_main
from app import storage


class _FakeCursor:
    def __init__(self, fetchone_result=(42,), rowcount=1):
        self.executed: list[tuple[str, tuple | list]] = []
        self._fetchone_result = fetchone_result
        self.rowcount = rowcount

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        self.executed.append((sql, params))

    def fetchone(self):
        return self._fetchone_result


def _fake_db(cursor: _FakeCursor):
    conn = MagicMock()
    conn.cursor.return_value = cursor

    @contextmanager
    def _ctx():
        yield conn

    return _ctx


def test_create_user_defaults_must_change_password_true():
    cur = _FakeCursor(fetchone_result=(7,))
    with patch.object(storage, "db_connect", _fake_db(cur)):
        uid = storage.create_user("alice", "Secret123!", "Alice", False, None)
    assert uid == 7
    sql, params = cur.executed[0]
    assert "must_change_password" in sql
    assert params[2] is True


def test_create_user_honors_must_change_password_false():
    cur = _FakeCursor(fetchone_result=(8,))
    with patch.object(storage, "db_connect", _fake_db(cur)):
        uid = storage.create_user("bob", "Secret123!", "Bob", False, None, must_change_password=False)
    assert uid == 8
    _, params = cur.executed[0]
    assert params[2] is False


def test_update_user_password_without_explicit_flag_rearms_must_change():
    cur = _FakeCursor(rowcount=1)
    with patch.object(storage, "db_connect", _fake_db(cur)):
        ok = storage.update_user(10, {"password": "NewPassword!1"})
    assert ok is True
    sql, params = cur.executed[0]
    assert "password_hash = %s" in sql
    assert "must_change_password = true" in sql
    assert params[-1] == 10


def test_update_user_password_with_explicit_false_does_not_force_true():
    cur = _FakeCursor(rowcount=1)
    with patch.object(storage, "db_connect", _fake_db(cur)):
        ok = storage.update_user(10, {"password": "NewPassword!1", "must_change_password": False})
    assert ok is True
    sql, params = cur.executed[0]
    assert "password_hash = %s" in sql
    assert "must_change_password = true" not in sql
    assert "must_change_password = %s" in sql
    assert False in params


def test_update_user_toggles_must_change_password_without_password():
    cur = _FakeCursor(rowcount=1)
    with patch.object(storage, "db_connect", _fake_db(cur)):
        ok = storage.update_user(11, {"must_change_password": True})
    assert ok is True
    sql, params = cur.executed[0]
    assert "must_change_password = %s" in sql
    assert params == [True, 11]


def test_auth_users_create_and_update_pass_must_change_password():
    client = TestClient(app_main.app)
    admin = {"user_id": 1, "username": "admin", "is_admin": True}
    with (
        patch.object(app_main, "_admin_user", return_value=admin),
        patch.object(app_main, "list_users", side_effect=[[], [{"user_id": 99, "username": "lia-agente", "is_admin": False, "is_active": True}]]),
        patch.object(app_main, "create_user", return_value=99) as mock_create,
        patch.object(app_main, "update_user", return_value=True) as mock_update,
    ):
        res_create = client.post(
            "/auth/users",
            json={"username": "lia-agente", "password": "Strong!Password99", "must_change_password": False},
        )
        assert res_create.status_code == 200
        assert mock_create.call_args.kwargs["must_change_password"] is False

        res_patch = client.patch(
            "/auth/users/99",
            json={"password": "Another!Password88", "must_change_password": False},
        )
        assert res_patch.status_code == 200
        passed_fields = mock_update.call_args.args[1]
        assert passed_fields["password"] == "Another!Password88"
        assert passed_fields["must_change_password"] is False

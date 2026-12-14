import pytest
from app import app as flask_app

@pytest.fixture
def app():
    yield flask_app

@pytest.fixture
def client(app):
    """Um cliente de teste para a aplicação."""
    return app.test_client()

def test_get_tasks(client):
    """Testa o endpoint para obter todas as tarefas ('/tasks')."""
    response = client.get('/tasks')
    assert response.status_code == 200
    assert response.is_json
    json_data = response.get_json()
    assert isinstance(json_data, list)


def test_task_lifecycle(client):
    created = client.post('/tasks', json={'title': 'write tests'})
    assert created.status_code == 201
    task = created.get_json()
    assert task['title'] == 'write tests'
    assert task['done'] is False

    listed = client.get('/tasks').get_json()
    assert task in listed

    updated = client.put(f"/tasks/{task['id']}", json={'done': True})
    assert updated.status_code == 200
    assert updated.get_json() == {'id': task['id'], 'title': 'write tests', 'done': True}

    deleted = client.delete(f"/tasks/{task['id']}")
    assert deleted.status_code == 200
    assert deleted.get_json() == {'result': True}
    assert all(t['id'] != task['id'] for t in client.get('/tasks').get_json())


def test_create_task_requires_title(client):
    response = client.post('/tasks', json={'done': True})
    assert response.status_code == 400
    assert 'error' in response.get_json()


def test_missing_task_returns_404(client):
    assert client.put('/tasks/999999', json={'done': True}).status_code == 404
    assert client.delete('/tasks/999999').status_code == 404


def test_update_with_empty_body_returns_400(client):
    task = client.post('/tasks', json={'title': 'x'}).get_json()
    response = client.put(f"/tasks/{task['id']}", json={})
    assert response.status_code == 400

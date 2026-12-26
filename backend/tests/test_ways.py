"""Questions about the way from one end of a program to the other."""

from __future__ import annotations


def test_the_ends_of_the_way_do_not_hide_what_the_question_is_about(new_client):
    """No web address is known here, and other code speaks of requests and databases."""
    from conftest import import_zip
    from test_api import ask

    files = {"errors.py": "def handle_database_error(request):\n    \"\"\"Handles a database error of a web request.\"\"\"\n    return request\n",
             "service.py": "from repository import store_pet\n\n\ndef save_pet(pet):\n    check_pet(pet)\n    store_pet(pet)\n\n\ndef check_pet(pet):\n    return pet\n",
             "repository.py": "def store_pet(pet):\n    connection.execute('INSERT INTO pets VALUES (?)', (pet,))\n", "schema.sql": "CREATE TABLE pets (\n  id INTEGER\n);\n"}
    client = new_client("ends@example.com")
    a = ask(client, import_zip(client, files, "ends"), "How does saving a pet get from the web request to the database?")["content"]
    assert "save_pet" in a.split("\n")[0] and "store_pet" in a and "handle_database_error" not in a.split("\n")[0], a

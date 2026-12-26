"""What happens when a program starts and stops, in order and with evidence."""

from __future__ import annotations

import pytest
from test_linking import Graph

from codescope.intel.overview import build_overview


def starts(files: dict[str, str]) -> list[dict]:
    g = Graph(files)
    return build_overview("shop", g.files, {p: s.count("\n") for p, s in files.items()}, g.linked, {})["lifecycle"]


STARTS = {
    "fastapi": ({"main.py": "from dotenv import load_dotenv\nfrom fastapi import FastAPI\nimport uvicorn\nfrom db import prepare\nfrom shop import router\nload_dotenv()\napp = FastAPI()\napp.add_middleware(Cors)\napp.include_router(router)\n\n@app.on_event('startup')\ndef begin():\n    prepare()\n\n"
                            "@app.on_event('shutdown')\ndef end(): pass\n\nif __name__ == '__main__':\n    uvicorn.run('main:app')\n",
                 "db.py": "def prepare():\n    '''Make the tables.'''\n    Base.metadata.create_all()\n", "shop.py": "from fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get('/x')\ndef x(): pass\n"},
                ["settings 6", "application 7", "middleware 8", "routes 9", "start 12", "call 13", "database 3", "server 19", "routes 4", "stop 16"]),
    "express": ({"server.js": "const app = require('./app');\nconnectDB();\napp.listen(3000);\nprocess.on('SIGTERM', stop);\n", "app.js": "const express = require('express');\nconst users = require('./users');\nconst app = express();\napp.use(helmet());\napp.use('/users', users);\nmodule.exports = app;\n",
                 "users.js": "const router = require('express').Router();\nrouter.get('/', list);\nfunction list() {}\nmodule.exports = router;\n"}, ["application 3", "middleware 4", "routes 5", "database 2", "server 3", "routes 2"]),
    "django": ({"manage.py": "from django.core.management import execute_from_command_line\n\ndef main():\n    execute_from_command_line([])\n\nif __name__ == '__main__':\n    main()\n", "site/settings.py": "ROOT_URLCONF = 'site.urls'\nMIDDLEWARE = []\nINSTALLED_APPS = []\n",
                "shop/apps.py": "from django.apps import AppConfig\n\nclass Shop(AppConfig):\n    def ready(self): pass\n"}, ["settings 3", "middleware 2", "routes 1", "call 7", "start 4", "server 4"]),
    "spring": ({"App.java": "@SpringBootApplication\nclass App {\n  public static void main(String[] a) { SpringApplication.run(App.class, a); }\n}\n", "Seed.java": "@Component\nclass Seed implements CommandLineRunner {\n  public void run(String... a) {}\n  @PreDestroy\n  void close() {}\n}\n",
                "Audit.java": "@Component\nclass Audit extends OncePerRequestFilter {}\n"}, ["application 3", "start 3", "middleware 1", "stop 5"]),
    "go": ({"main.go": "package main\n\nfunc main() {\n\tdb, _ := sql.Open(\"pg\", \"x\")\n\tr := gin.Default()\n\tr.Use(Log())\n\troutes(r, db)\n\tr.Run(\":80\")\n}\n\nfunc Log() gin.HandlerFunc { return nil }\n\nfunc routes(r *gin.Engine, db *sql.DB) {\n\tr.GET(\"/x\", x)\n}\n\nfunc x(c *gin.Context) {}\n"},
           ["database 4", "application 5", "middleware 6", "server 8", "routes 14"]),
}


@pytest.mark.parametrize("framework", STARTS)
def test_the_start_of_a_program_in_order(framework):
    files, expected = STARTS[framework]
    found = starts(files)
    assert [f"{s['stage']} {s['line']}" for s in found[0]["steps"]] == expected
    for x in found:
        for s in x["steps"]:
            assert s["path"] in files and 0 < s["line"] <= files[s["path"]].count("\n") and s["text"] and s["certainty"] in ("verified", "inferred")


def test_a_library_has_no_life_of_its_own():
    assert starts({"lib/text.py": "def shout(x):\n    return x.upper()\n"}) == []


def test_running_and_listening_elsewhere_is_not_a_server():
    assert starts({"tool.py": "def main():\n    job.run()\n    subprocess.run(['x'])\n    events.listen(go)\n\nif __name__ == '__main__':\n    main()\n"}) == []


def test_a_step_under_a_condition_says_so_also_through_a_call():
    steps = starts({"main.py": "from fastapi import FastAPI\nimport uvicorn\napp = FastAPI()\nif settings.DEBUG:\n    prepare()\nelse:\n    app.add_middleware(Cache)\n\ndef prepare():\n    if first:\n        Base.metadata.create_all()\n    app.add_middleware(Log)\n\nif __name__ == '__main__':\n    uvicorn.run(app)\n"})[0]["steps"]
    assert [(s["stage"], s["when"]) for s in steps] == [("application", ""), ("call", "settings.DEBUG"), ("database", "settings.DEBUG and first"), ("middleware", "settings.DEBUG"), ("middleware", "not (settings.DEBUG)"), ("server", "")]
    steps = starts({"main.go": "package main\n\nfunc main() {\n\tdb, err := sql.Open(\"pg\", \"x\")\n\tif os.Getenv(\"MIGRATE\") != \"\" {\n\t\tdb.AutoMigrate()\n\t}\n\thttp.ListenAndServe(\":80\", nil)\n}\n"})[0]["steps"]
    assert [s["when"] for s in steps] == ["", "os.Getenv(\"MIGRATE\") != \"\"", ""]


def test_an_order_that_the_source_does_not_state_is_not_claimed():
    hooks = "from fastapi import FastAPI\napp = FastAPI()\n\n@app.on_event('startup')\ndef one(): pass\n\n@app.on_event('startup')\ndef two(): pass\n"
    found = starts({"main.py": hooks, "worker.py": "import uvicorn\nfrom fastapi import FastAPI\napi = FastAPI()\napi.add_middleware(X)\n"})
    assert [x["ordered"] for x in found] == [True, False] and [s["ordered"] for s in found[0]["steps"]] == [True, True, False]

"""What is supported for each framework, how well, and how that was tested. ``scripts/make_docs.py`` writes the document from it.

A row may only say "supported" when a real open-source project was read with expectations that were written down before the
first run (a file in ``frameworks/``), and when a test in this repository covers the constructs. ``tests/test_framework_support.py``
refuses a row that does not have both. ``FIRST`` keeps the result of the first run, before anything was changed because of it.
"""

from __future__ import annotations

FIRST = {  # project -> (statements that held, statements) in the first run against the engine of the day
    "nestjs": (19, 21), "express-prisma": (7, 17), "django": (11, 17), "flask": (16, 16), "fastapi": (12, 13), "spring": (11, 11), "aspnet": (8, 14), "rails": (16, 18), "laravel": (14, 19),
    "gin": (5, 19), "echo": (4, 16), "axum": (14, 16), "actix": (6, 15), "phoenix": (1, 19), "angular": (4, 15), "vue": (6, 14), "react": (7, 15), "sveltekit": (8, 11), "remix": (5, 14), "nextjs": (13, 13),
    "nuxt": (7, 12), "tauri": (4, 9), "fastify": (2, 11), "graphql": (8, 14), "trpc": (3, 8), "sequelize": (1, 7), "mern": (8, 8), "voting": (10, 10), "compose-android": (8, 10), "flutter": (8, 8),
    "bullmq": (0, 1), "drizzle": (5, 8), "electron": (0, 7), "helm": (4, 8), "hono-bullmq": (2, 7), "jpa": (11, 12), "kafka": (5, 10), "mongoose": (7, 14), "openapi": (0, 5), "rabbitmq-go": (0, 3),
    "rabbitmq-node": (0, 3), "rabbitmq-python": (3, 3), "react-native": (0, 7), "socketio": (7, 8), "swiftui": (7, 7), "websocket": (4, 6), "celery": (8, 8), "terraform": (5, 5), "fiber": (12, 13), "machine-learning": (7, 7)}
BUILT_FIRST = {"grpc", "astro", "notebooks", "solidity"}  # nothing was there before, so the first run came after it was built

S, P, N = "supported", "partial", "not supported"
C = "tests/test_framework_support.py"
F, L, G, M = "tests/test_frameworks.py", "tests/test_config_links.py", "tests/test_guards.py", "tests/test_frameworks_more.py"

# (area, name, state, projects, test, what is read, what is not)
ROWS: list[tuple[str, str, str, str, str, str, str]] = [
    ("Web", "React", S, "react mern socketio", f"{C}::react", "Components and what they show, React Router addresses (elements, lists, lazy, nested), requests", "Which component changes which part of a store"),
    ("Web", "Next.js", S, "nextjs trpc drizzle", f"{C}::next.js", "Pages and API routes of both routers, exported handlers", "Middleware files, server actions, parallel routes"),
    ("Web", "Vue", S, "vue", f"{C}::vue router", "Components, templates, Vue Router addresses, requests", "Vuex and Pinia: which action changes which state"),
    ("Web", "Nuxt", S, "nuxt", f"{C}::nuxt", "Pages, components by their folder, server files", "Composables that Nuxt imports by itself are found by their name only"),
    ("Web", "Angular", S, "angular", f"{C}::angular", "Routes (also loaded later), guards, templates by selector, requests", "Pipes and directives in templates, projects built only from old NgModules"),
    ("Web", "Svelte and SvelteKit", S, "sveltekit", f"{C}::sveltekit", "Components, pages, endpoints, form actions", "Stores"),
    ("Web", "Remix", S, "remix", f"{C}::remix", "Addresses in file names, loaders, actions, pages", "Routes that a configuration file defines"),
    ("Web", "Astro", S, "astro", f"{C}::astro", "Pages, endpoints, the script at the top, components in the template", "Content collections"),
    ("Server", "Express", S, "express-prisma mongoose sequelize", f"{C}::express", "Routes over several files, middleware, chained routers", "Addresses made in a loop"),
    ("Server", "Fastify", S, "fastify", f"{C}::fastify", "Routes, prefixes, folders that are loaded", "Hooks of a folder (autohooks)"),
    ("Server", "NestJS", S, "nestjs", f"{C}::nestjs", "Controllers, injected services, guards, middleware for some routes", "Which module may see which provider"),
    ("Server", "Hono", S, "hono-bullmq", f"{C}::hono", "Routes, base paths, routers handed to methods", ""),
    ("Server", "Django", S, "django", f"{C}::django", "Addresses, class-based views, REST framework, models, signals", "The admin, middleware written as a chain of settings files"),
    ("Server", "Flask", S, "flask", f"{F}::test_routes", "Blueprints, routes, decorators in front", ""),
    ("Server", "FastAPI", S, "fastapi celery", f"{C}::fastapi", "Routers, prefixes, dependencies", ""),
    ("Server", "Spring Boot", S, "spring jpa kafka", f"{F}::test_routes", "Controllers, injected classes, security annotations", "Queries in MyBatis XML files, GraphQL fields of DGS below the first level"),
    ("Server", "ASP.NET Core", S, "aspnet", f"{C}::ef core", "Attribute and minimal routes, authorization, pipeline", "Handlers that MediatR finds by the type of the request are inferred"),
    ("Server", "Ruby on Rails", S, "rails", f"{C}::rails", "Resources, nested and collection routes, actions before", "Routes that a library adds, such as Devise"),
    ("Server", "Laravel", S, "laravel", f"{C}::laravel", "Routes, resources, groups, middleware", "Policies and gates"),
    ("Server", "Gin", S, "gin", f"{C}::gin", "Groups, also handed to other packages, middleware", ""),
    ("Server", "Echo", S, "echo", f"{C}::echo", "Groups, handlers that are methods", ""),
    ("Server", "Fiber", S, "fiber", f"{C}::fiber", "Groups, middleware, handlers that are methods", ""),
    ("Server", "Axum", S, "axum", f"{C}::actix and axum", "Routers, nested and merged, handlers in modules", "Layers in front of a part of the routes"),
    ("Server", "Actix Web", S, "actix", f"{C}::actix and axum", "Scopes, resources, attribute routes", ""),
    ("Server", "Phoenix", S, "phoenix", f"{C}::phoenix", "Scopes, resources, pipelines, plugs, LiveView addresses", "Channels, events inside LiveView"),
    ("Mobile and desktop", "Android", S, "compose-android", f"{C}::android", "The first screen, view models, Room", "Screens in XML, services, broadcasts"),
    ("Mobile and desktop", "Jetpack Compose", S, "compose-android", f"{C}::android", "Which screen shows which part", "Addresses of a navigation graph"),
    ("Mobile and desktop", "SwiftUI", S, "swiftui", f"{C}::swiftui", "Which view shows which", "State that is handed down through the environment"),
    ("Mobile and desktop", "Flutter", S, "flutter", f"{M}::test_flutter_widgets_render_widgets", "Widgets and what they show, go_router addresses", "Named routes of the Navigator as addresses"),
    ("Mobile and desktop", "React Native", S, "react-native", f"{C}::react native", "Components, screens of React Navigation, the first file", "Native modules"),
    ("Mobile and desktop", "Electron", S, "electron", f"{C}::electron", "Messages between the window and the main process, the start", "What contextBridge gives to a page is found by the message, not by the name on window"),
    ("Mobile and desktop", "Tauri", S, "tauri", f"{C}::tauri", "Commands from the page to Rust, events", "Capabilities"),
    ("Data", "Prisma", S, "express-prisma remix graphql", f"{C}::prisma", "Models, relations, reads and writes", "Raw queries"),
    ("Data", "TypeORM", S, "nestjs", f"{F}::test_queries_reach_the_stored_type", "Entities, relations, repositories", "Query builders with aliases"),
    ("Data", "Sequelize", S, "sequelize", f"{C}::sequelize", "Definitions with and without a variable, relations, reads and writes", ""),
    ("Data", "Drizzle", S, "drizzle hono-bullmq", f"{C}::drizzle", "Tables, reads and writes", "Relations that are declared with relations()"),
    ("Data", "SQLAlchemy", S, "flask", f"{F}::test_queries_reach_the_stored_type", "Tables, relations, queries on a model and through a session", ""),
    ("Data", "Hibernate (JPA)", S, "jpa kafka", f"{F}::test_queries_reach_the_stored_type", "Entities, relations, Spring Data repositories", "Queries in method names are not taken apart"),
    ("Data", "Entity Framework Core", S, "aspnet", f"{C}::ef core", "Entities that a context stores, relations", "Relations that only OnModelCreating states"),
    ("Data", "Active Record", S, "rails", f"{F}::test_queries_reach_the_stored_type", "Models, relations, queries", "Polymorphic relations"),
    ("Data", "Eloquent", S, "laravel", f"{F}::test_the_user_of_laravel_is_a_model", "Models, relations, queries", "Relations in traits are found for the trait only"),
    ("Data", "GORM", S, "gin echo", f"{C}::gorm", "Models with and without tags, relations", ""),
    ("Data", "Mongoose", S, "mongoose", f"{C}::mongoose", "Schemas, references, reads and writes", "Virtual fields"),
    ("Data", "Ecto", S, "phoenix", f"{C}::phoenix", "Schemas, relations, repo calls, queries", ""),
    ("Data", "Room", S, "compose-android", f"{C}::android", "Entities, queries in annotations", ""),
    ("Communication", "GraphQL", S, "graphql", f"{C}::graphql", "Schemas and the functions behind them (JavaScript, TypeScript, Python, Java, Kotlin, Go), queries that pages send", "C#, Ruby and PHP servers"),
    ("Communication", "gRPC", S, "grpc", f"{C}::grpc", "Services, servers and clients in Go, Python, Node.js, Java, C#; Kotlin, Ruby, Rust and PHP by the same rules, not measured", ""),
    ("Communication", "tRPC", S, "trpc drizzle", f"{C}::trpc", "Procedures, nested routers, calls from pages", ""),
    ("Communication", "WebSocket", S, "websocket socketio", f"{C}::websocket", "Connections from pages to their address, events of Socket.IO", "Messages of a plain WebSocket have no name to follow"),
    ("Communication", "OpenAPI", S, "openapi", f"{C}::openapi", "Addresses that only the document states, with the function that answers", ""),
    ("Communication", "Kafka", S, "kafka", f"{C}::kafka", "Spring templates, listeners and streams, KafkaJS, Python consumers with a named topic", "Topics that are given when the program starts"),
    ("Communication", "RabbitMQ", S, "rabbitmq-python rabbitmq-node rabbitmq-go", f"{C}::rabbitmq", "Queues in Python, Node.js and Go; Spring and the Java client by the same rules, not measured", "Exchanges with patterns"),
    ("Communication", "Celery", S, "celery", f"{F}::test_a_sender_leads_to_the_function_that_runs", "Tasks and who starts them", ""),
    ("Communication", "BullMQ", S, "bullmq hono-bullmq", f"{C}::bullmq", "Queues and workers, also with names in constants", "Flows of several jobs"),
    ("Infrastructure", "Docker", S, "voting", f"{L}::test_dockerfile_stages_and_variables", "Stages, copied files, variables", ""),
    ("Infrastructure", "Docker Compose", S, "voting celery", f"{L}::test_yaml_anchors_merge_keys_and_services", "Services, what they build, what they wait for", ""),
    ("Infrastructure", "Kubernetes", S, "grpc voting", "tests/test_configuration.py::test_containers_and_pipelines", "Deployments, services and the images they run", "Kustomize overlays, custom resources"),
    ("Infrastructure", "Helm", S, "helm grpc", f"{C}::helm", "Values and where they are used, named templates", "Charts inside charts"),
    ("Infrastructure", "Terraform", S, "terraform", f"{L}::test_terraform_names_stay_in_their_folder", "Resources, variables, outputs, local modules", "Modules from a registry"),
    ("Infrastructure", "GitHub Actions", S, "terraform", f"{L}::test_workflow_jobs_and_local_actions", "Jobs, their order, local actions", "Actions from other repositories"),
    ("Others", "Jupyter notebooks", S, "notebooks machine-learning", f"{C}::test_a_notebook_becomes_a_script", "Cells as one script, with text as comments", "Results and pictures are left out. Notebooks in Julia are shown as text"),
    ("Others", "Elixir", S, "phoenix", f"{C}::phoenix", "Modules, functions with several forms, pipes, aliases", "What macros add"),
    ("Others", "Solidity", S, "solidity", f"{C}::solidity", "Contracts, inheritance, modifiers, events", "Assembly"),
    ("Others", "Machine learning in Python", S, "notebooks machine-learning", f"{C}::a script that only the readme mentions", "Models as classes, training scripts, notebooks", "Layers of a model as a picture"),
    ("Others", "Koa, Symfony, Sinatra, Ktor, http4s, Akka HTTP, Vapor, shelf, Rocket, Crow, plumber, Shiny, Lapis", P, "", "", "Routes, each with a test of its own", "Not measured on a real project with expectations written before"),
    ("Others", "GitLab CI, Diesel, SQLx, Exposed, Fluent", P, "", "", "Jobs, tables and queries, each with a test", "Not measured on their own"),
    ("Others", "Vuex, Pinia, Redux, Zustand", P, "", "", "Functions and calls like any code", "Which action changes which part of the state"),
    ("Others", "Objective-C, Visual Basic, COBOL, Perl, Haskell, Clojure, Erlang, Zig, Julia, Nim", N, "", "", "Files can be read and searched", "No structure"),
    ("Others", "Unity and Unreal scenes, Figma, low-code tools", N, "", "", "", "Not read"),
]

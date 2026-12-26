# Framework support

What RepoClew understands of each framework, and how that was tested. The tables are generated from `backend/evaluation/framework_table.py`.

- **Supported** means three things together: a real open-source project was read, what had to be found there was written down from its source before the first run, and a test in this repository covers the constructs. It does not mean that every form of the framework is understood; the column "What is not" names the gaps that are known.
- **Partial** means that something is read and tested, but was not measured in this way.
- **Not supported** means that the files can be opened and searched at most.

## How it was measured

One person (the author of the engine) read the source of each project and wrote statements such as `route GET /api/articles -> findAll` or `relates Article User`. Then the engine read the same commit. Where a statement did not hold, the engine was improved until it did, so the final result says that these projects are understood and not how the engine does on a project it has never seen. The column "Held in the first run" is the better guess for that. A few statements were themselves wrong (a miscounted number of addresses, a name of a file in place of a function) and were corrected against the source.

Run it again, with a network connection (nothing in the projects is executed):

```powershell
cd backend; uv run python -m evaluation.frameworks
```

<!-- generated -->

### Web

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| React | Supported | Components and what they show, React Router addresses (elements, lists, lazy, nested), requests | Which component changes which part of a store | [react](#react), [mern](#mern), [socketio](#socketio) |
| Next.js | Supported | Pages and API routes of both routers, exported handlers | Middleware files, server actions, parallel routes | [nextjs](#nextjs), [trpc](#trpc), [drizzle](#drizzle) |
| Vue | Supported | Components, templates, Vue Router addresses, requests | Vuex and Pinia: which action changes which state | [vue](#vue) |
| Nuxt | Supported | Pages, components by their folder, server files | Composables that Nuxt imports by itself are found by their name only | [nuxt](#nuxt) |
| Angular | Supported | Routes (also loaded later), guards, templates by selector, requests | Pipes and directives in templates, projects built only from old NgModules | [angular](#angular) |
| Svelte and SvelteKit | Supported | Components, pages, endpoints, form actions | Stores | [sveltekit](#sveltekit) |
| Remix | Supported | Addresses in file names, loaders, actions, pages | Routes that a configuration file defines | [remix](#remix) |
| Astro | Supported | Pages, endpoints, the script at the top, components in the template | Content collections | [astro](#astro) |

### Server

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| Express | Supported | Routes over several files, middleware, chained routers | Addresses made in a loop | [express-prisma](#express-prisma), [mongoose](#mongoose), [sequelize](#sequelize) |
| Fastify | Supported | Routes, prefixes, folders that are loaded | Hooks of a folder (autohooks) | [fastify](#fastify) |
| NestJS | Supported | Controllers, injected services, guards, middleware for some routes | Which module may see which provider | [nestjs](#nestjs) |
| Hono | Supported | Routes, base paths, routers handed to methods |  | [hono-bullmq](#hono-bullmq) |
| Django | Supported | Addresses, class-based views, REST framework, models, signals | The admin, middleware written as a chain of settings files | [django](#django) |
| Flask | Supported | Blueprints, routes, decorators in front |  | [flask](#flask) |
| FastAPI | Supported | Routers, prefixes, dependencies |  | [fastapi](#fastapi), [celery](#celery) |
| Spring Boot | Supported | Controllers, injected classes, security annotations | Queries in MyBatis XML files, GraphQL fields of DGS below the first level | [spring](#spring), [jpa](#jpa), [kafka](#kafka) |
| ASP.NET Core | Supported | Attribute and minimal routes, authorization, pipeline | Handlers that MediatR finds by the type of the request are inferred | [aspnet](#aspnet) |
| Ruby on Rails | Supported | Resources, nested and collection routes, actions before | Routes that a library adds, such as Devise | [rails](#rails) |
| Laravel | Supported | Routes, resources, groups, middleware | Policies and gates | [laravel](#laravel) |
| Gin | Supported | Groups, also handed to other packages, middleware |  | [gin](#gin) |
| Echo | Supported | Groups, handlers that are methods |  | [echo](#echo) |
| Fiber | Supported | Groups, middleware, handlers that are methods |  | [fiber](#fiber) |
| Axum | Supported | Routers, nested and merged, handlers in modules | Layers in front of a part of the routes | [axum](#axum) |
| Actix Web | Supported | Scopes, resources, attribute routes |  | [actix](#actix) |
| Phoenix | Supported | Scopes, resources, pipelines, plugs, LiveView addresses | Channels, events inside LiveView | [phoenix](#phoenix) |

### Mobile and desktop

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| Android | Supported | The first screen, view models, Room | Screens in XML, services, broadcasts | [compose-android](#compose-android) |
| Jetpack Compose | Supported | Which screen shows which part | Addresses of a navigation graph | [compose-android](#compose-android) |
| SwiftUI | Supported | Which view shows which | State that is handed down through the environment | [swiftui](#swiftui) |
| Flutter | Supported | Widgets and what they show, go_router addresses | Named routes of the Navigator as addresses | [flutter](#flutter) |
| React Native | Supported | Components, screens of React Navigation, the first file | Native modules | [react-native](#react-native) |
| Electron | Supported | Messages between the window and the main process, the start | What contextBridge gives to a page is found by the message, not by the name on window | [electron](#electron) |
| Tauri | Supported | Commands from the page to Rust, events | Capabilities | [tauri](#tauri) |

### Data

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| Prisma | Supported | Models, relations, reads and writes | Raw queries | [express-prisma](#express-prisma), [remix](#remix), [graphql](#graphql) |
| TypeORM | Supported | Entities, relations, repositories | Query builders with aliases | [nestjs](#nestjs) |
| Sequelize | Supported | Definitions with and without a variable, relations, reads and writes |  | [sequelize](#sequelize) |
| Drizzle | Supported | Tables, reads and writes | Relations that are declared with relations() | [drizzle](#drizzle), [hono-bullmq](#hono-bullmq) |
| SQLAlchemy | Supported | Tables, relations, queries on a model and through a session |  | [flask](#flask) |
| Hibernate (JPA) | Supported | Entities, relations, Spring Data repositories | Queries in method names are not taken apart | [jpa](#jpa), [kafka](#kafka) |
| Entity Framework Core | Supported | Entities that a context stores, relations | Relations that only OnModelCreating states | [aspnet](#aspnet) |
| Active Record | Supported | Models, relations, queries | Polymorphic relations | [rails](#rails) |
| Eloquent | Supported | Models, relations, queries | Relations in traits are found for the trait only | [laravel](#laravel) |
| GORM | Supported | Models with and without tags, relations |  | [gin](#gin), [echo](#echo) |
| Mongoose | Supported | Schemas, references, reads and writes | Virtual fields | [mongoose](#mongoose) |
| Ecto | Supported | Schemas, relations, repo calls, queries |  | [phoenix](#phoenix) |
| Room | Supported | Entities, queries in annotations |  | [compose-android](#compose-android) |

### Communication

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| GraphQL | Supported | Schemas and the functions behind them (JavaScript, TypeScript, Python, Java, Kotlin, Go), queries that pages send | C#, Ruby and PHP servers | [graphql](#graphql) |
| gRPC | Supported | Services, servers and clients in Go, Python, Node.js, Java, C#; Kotlin, Ruby, Rust and PHP by the same rules, not measured |  | [grpc](#grpc) |
| tRPC | Supported | Procedures, nested routers, calls from pages |  | [trpc](#trpc), [drizzle](#drizzle) |
| WebSocket | Supported | Connections from pages to their address, events of Socket.IO | Messages of a plain WebSocket have no name to follow | [websocket](#websocket), [socketio](#socketio) |
| OpenAPI | Supported | Addresses that only the document states, with the function that answers |  | [openapi](#openapi) |
| Kafka | Supported | Spring templates, listeners and streams, KafkaJS, Python consumers with a named topic | Topics that are given when the program starts | [kafka](#kafka) |
| RabbitMQ | Supported | Queues in Python, Node.js and Go; Spring and the Java client by the same rules, not measured | Exchanges with patterns | [rabbitmq-python](#rabbitmq-python), [rabbitmq-node](#rabbitmq-node), [rabbitmq-go](#rabbitmq-go) |
| Celery | Supported | Tasks and who starts them |  | [celery](#celery) |
| BullMQ | Supported | Queues and workers, also with names in constants | Flows of several jobs | [bullmq](#bullmq), [hono-bullmq](#hono-bullmq) |

### Infrastructure

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| Docker | Supported | Stages, copied files, variables |  | [voting](#voting) |
| Docker Compose | Supported | Services, what they build, what they wait for |  | [voting](#voting), [celery](#celery) |
| Kubernetes | Supported | Deployments, services and the images they run | Kustomize overlays, custom resources | [grpc](#grpc), [voting](#voting) |
| Helm | Supported | Values and where they are used, named templates | Charts inside charts | [helm](#helm), [grpc](#grpc) |
| Terraform | Supported | Resources, variables, outputs, local modules | Modules from a registry | [terraform](#terraform) |
| GitHub Actions | Supported | Jobs, their order, local actions | Actions from other repositories | [terraform](#terraform) |

### Others

| | State | What is read | What is not | Checked on |
| --- | --- | --- | --- | --- |
| Jupyter notebooks | Supported | Cells as one script, with text as comments | Results and pictures are left out. Notebooks in Julia are shown as text | [notebooks](#notebooks), [machine-learning](#machine-learning) |
| Elixir | Supported | Modules, functions with several forms, pipes, aliases | What macros add | [phoenix](#phoenix) |
| Solidity | Supported | Contracts, inheritance, modifiers, events | Assembly | [solidity](#solidity) |
| Machine learning in Python | Supported | Models as classes, training scripts, notebooks | Layers of a model as a picture | [notebooks](#notebooks), [machine-learning](#machine-learning) |
| Koa, Symfony, Sinatra, Ktor, http4s, Akka HTTP, Vapor, shelf, Rocket, Crow, plumber, Shiny, Lapis | Partial | Routes, each with a test of its own | Not measured on a real project with expectations written before | – |
| GitLab CI, Diesel, SQLx, Exposed, Fluent | Partial | Jobs, tables and queries, each with a test | Not measured on their own | – |
| Vuex, Pinia, Redux, Zustand | Partial | Functions and calls like any code | Which action changes which part of the state | – |
| Objective-C, Visual Basic, COBOL, Perl, Haskell, Clojure, Erlang, Zig, Julia, Nim | Not supported | Files can be read and searched | No structure | – |
| Unity and Unreal scenes, Figma, low-code tools | Not supported |  | Not read | – |

### The projects

| Project | Commit | Covers | Statements | Held in the first run |
| --- | --- | --- | --- | --- |
| <a id="actix"></a>actix | [fairingrey/actix-realworld-example-app](https://github.com/fairingrey/actix-realworld-example-app/tree/8348aedd51e1462ed38e51c8e66fc1c1995bf756/) | Actix Web, Diesel | 15 | 6 of 15 |
| <a id="angular"></a>angular | [realworld-apps/angular-realworld-example-app](https://github.com/realworld-apps/angular-realworld-example-app/tree/a7a19c511b0b25aab1d929a4c0fe6ba55aaeff5c/) | Angular | 15 | 4 of 15 |
| <a id="aspnet"></a>aspnet | [realworld-apps/aspnetcore-realworld-example-app](https://github.com/realworld-apps/aspnetcore-realworld-example-app/tree/dc4c19f5c55f7f75520033c1b55574fc28532cff/) | ASP.NET Core, Entity Framework Core | 14 | 8 of 14 |
| <a id="astro"></a>astro | [satnaing/astro-paper](https://github.com/satnaing/astro-paper/tree/217c4e3362aa481951a6e1cc8ebde4a468f1074c/) | Astro | 11 | built first |
| <a id="axum"></a>axum | [launchbadge/realworld-axum-sqlx](https://github.com/launchbadge/realworld-axum-sqlx/tree/f1b25654773228297e35c292f357d33b7121a101/) | Axum, SQLx | 16 | 14 of 16 |
| <a id="bullmq"></a>bullmq | [taskforcesh/bullmq-mailbot](https://github.com/taskforcesh/bullmq-mailbot/tree/e7fb546a6ab0fd7cb4eda458f7a6d0e011e717c6/) | BullMQ | 1 | 0 of 1 |
| <a id="celery"></a>celery | [testdrivenio/fastapi-celery](https://github.com/testdrivenio/fastapi-celery/tree/191ff138701777838c363772253f73a276c16d68/) | Celery, FastAPI, Docker Compose | 7 | 8 of 8 |
| <a id="compose-android"></a>compose-android | [android/architecture-samples](https://github.com/android/architecture-samples/tree/ee66e1526b84c026615df032c705842b7d2a521f/) | Android, Jetpack Compose, Room, Hilt | 10 | 8 of 10 |
| <a id="django"></a>django | [gothinkster/django-realworld-example-app](https://github.com/gothinkster/django-realworld-example-app/tree/29c9d42831fa0cfc5a4aa7561f674396eacf20a2/) | Django, Django REST framework | 17 | 11 of 17 |
| <a id="drizzle"></a>drizzle | [mattddean/t3-app-router-edge-drizzle](https://github.com/mattddean/t3-app-router-edge-drizzle/tree/fef10b2384a8952f03debbabdc27fa462076d5d0/) | Drizzle, tRPC | 11 | 5 of 8 |
| <a id="echo"></a>echo | [xesina/golang-echo-realworld-example-app](https://github.com/xesina/golang-echo-realworld-example-app/tree/e578590b51e93440c5bdfdb5a98578679c0ee383/) | Echo, GORM | 16 | 4 of 16 |
| <a id="electron"></a>electron | [sindresorhus/caprine](https://github.com/sindresorhus/caprine/tree/c3cbcf94e0c2f964fc9a709a8192625e57ce5206/) | Electron (electron-better-ipc) | 7 | 0 of 7 |
| <a id="express-prisma"></a>express-prisma | [gothinkster/node-express-realworld-example-app](https://github.com/gothinkster/node-express-realworld-example-app/tree/30b68e1e881462b2f4164ea09ab4c4f5699c7b0b/) | Express, Prisma | 17 | 7 of 17 |
| <a id="fastapi"></a>fastapi | [nsidnev/fastapi-realworld-example-app](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c/) | FastAPI | 13 | 12 of 13 |
| <a id="fastify"></a>fastify | [fastify/demo](https://github.com/fastify/demo/tree/d4ee38fa6bac369cddda762110b90829381ed7da/) | Fastify, Knex | 11 | 2 of 11 |
| <a id="fiber"></a>fiber | [gofiber/recipes](https://github.com/gofiber/recipes/tree/5ea59c270ad1448e169dbbd211d2fcdb371e54b5/auth-jwt/) | Fiber, GORM | 13 | 12 of 13 |
| <a id="flask"></a>flask | [gothinkster/flask-realworld-example-app](https://github.com/gothinkster/flask-realworld-example-app/tree/4b95fb2227dfeb5dd1a45d89b2bf48630b93fd28/) | Flask, SQLAlchemy | 16 | 16 of 16 |
| <a id="flutter"></a>flutter | [brianegan/flutter_architecture_samples](https://github.com/brianegan/flutter_architecture_samples/tree/d898d1329e04e5b5fbdef1285b39ef975a6b8efa/vanilla/) | Flutter | 8 | 8 of 8 |
| <a id="gin"></a>gin | [realworld-apps/golang-gin-realworld-example-app](https://github.com/realworld-apps/golang-gin-realworld-example-app/tree/de2be2ab883217c609a22b3872f200d9fad9cfb9/) | Gin, GORM | 19 | 5 of 19 |
| <a id="graphql"></a>graphql | [howtographql/graphql-js](https://github.com/howtographql/graphql-js/tree/e0a3a21dbf8e594226250b04fdc0a5776493e64d/) | GraphQL (Apollo Server), Prisma | 14 | 8 of 14 |
| <a id="grpc"></a>grpc | [GoogleCloudPlatform/microservices-demo](https://github.com/GoogleCloudPlatform/microservices-demo/tree/097f332bca595d1fa12c1550cf993467bbf5dab3/) | gRPC (Go, Python, Node.js, Java, C#), Kubernetes, Helm | 19 | built first |
| <a id="helm"></a>helm | [stefanprodan/podinfo](https://github.com/stefanprodan/podinfo/tree/8d518d18f69df320d0ef90f6f668aa7c2a6586ba/) | Helm, Kubernetes, gorilla/mux, gRPC | 8 | 4 of 8 |
| <a id="hono-bullmq"></a>hono-bullmq | [Joker666/hono-starter](https://github.com/Joker666/hono-starter/tree/87b8d423ef341c3d5d5a05cd5d2fbe32d1169ce4/) | Hono, BullMQ, Drizzle | 7 | 2 of 7 |
| <a id="jpa"></a>jpa | [spring-projects/spring-petclinic](https://github.com/spring-projects/spring-petclinic/tree/3be767b4d6ebde5e331302c546d31a3e6884737c/) | Spring Boot, JPA (Hibernate) | 12 | 11 of 12 |
| <a id="kafka"></a>kafka | [piomin/sample-spring-kafka-microservices](https://github.com/piomin/sample-spring-kafka-microservices/tree/dd5586f826131b9bf3eedc801cdc15e958dc4f79/) | Kafka, Kafka Streams (Spring) | 10 | 5 of 10 |
| <a id="laravel"></a>laravel | [gothinkster/laravel-realworld-example-app](https://github.com/gothinkster/laravel-realworld-example-app/tree/e45c37c8a5f57131c9d239f1fc104c227e66b6ee/) | Laravel, Eloquent | 19 | 14 of 19 |
| <a id="machine-learning"></a>machine-learning | [ageron/handson-ml3](https://github.com/ageron/handson-ml3/tree/ef1c9f5ab11083584635b9b3a7846f49c58a6084/) | Jupyter notebooks, scikit-learn, TensorFlow | 7 | 7 of 7 |
| <a id="mern"></a>mern | [mongodb-developer/mern-stack-example](https://github.com/mongodb-developer/mern-stack-example/tree/030c7a4e4f32c3f3db7688456552434634cfb14e/) | React Router (data routers), Express, MongoDB driver | 8 | 8 of 8 |
| <a id="mongoose"></a>mongoose | [bradtraversy/devcamper-api](https://github.com/bradtraversy/devcamper-api/tree/c9e7bd7f7f123552562f047473f801bb66e6806c/) | Mongoose, Express | 14 | 7 of 14 |
| <a id="nestjs"></a>nestjs | [lujakob/nestjs-realworld-example-app](https://github.com/lujakob/nestjs-realworld-example-app/tree/c1c2cc4e448b279ff083272df1ac50d20c3304fa/) | NestJS, TypeORM | 21 | 19 of 21 |
| <a id="nextjs"></a>nextjs | [reck1ess/next-realworld-example-app](https://github.com/reck1ess/next-realworld-example-app/tree/be9ef569bc395975d98c1973fac23ba9277797e7/) | Next.js (pages) | 13 | 13 of 13 |
| <a id="notebooks"></a>notebooks | [karpathy/nanoGPT](https://github.com/karpathy/nanoGPT/tree/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/) | Jupyter notebooks, PyTorch | 11 | built first |
| <a id="nuxt"></a>nuxt | [nuxt/movies](https://github.com/nuxt/movies/tree/e4653339df48f19f0b7fe349a2d6ffd8578ec228/) | Nuxt | 12 | 7 of 12 |
| <a id="openapi"></a>openapi | [swagger-api/swagger-petstore](https://github.com/swagger-api/swagger-petstore/tree/5cb909fc7780bc708151bce0014939acba8b212a/) | OpenAPI | 5 | 0 of 5 |
| <a id="phoenix"></a>phoenix | [gothinkster/elixir-phoenix-realworld-example-app](https://github.com/gothinkster/elixir-phoenix-realworld-example-app/tree/8620fb2829703051cdbd032f93be6cd941c4810e/) | Elixir, Phoenix, Ecto | 19 | 1 of 19 |
| <a id="rabbitmq-go"></a>rabbitmq-go | [rabbitmq/rabbitmq-tutorials](https://github.com/rabbitmq/rabbitmq-tutorials/tree/ec0741cfcd3596525c7c0599fc5841b22193c332/go/) | RabbitMQ (Go) | 3 | 0 of 3 |
| <a id="rabbitmq-node"></a>rabbitmq-node | [rabbitmq/rabbitmq-tutorials](https://github.com/rabbitmq/rabbitmq-tutorials/tree/ec0741cfcd3596525c7c0599fc5841b22193c332/javascript-nodejs/) | RabbitMQ (Node.js, amqplib) | 3 | 0 of 3 |
| <a id="rabbitmq-python"></a>rabbitmq-python | [rabbitmq/rabbitmq-tutorials](https://github.com/rabbitmq/rabbitmq-tutorials/tree/ec0741cfcd3596525c7c0599fc5841b22193c332/python/) | RabbitMQ (Python, pika) | 3 | 3 of 3 |
| <a id="rails"></a>rails | [gothinkster/rails-realworld-example-app](https://github.com/gothinkster/rails-realworld-example-app/tree/a2ae4fff78b3337683cea988c023281dcb5551b9/) | Ruby on Rails, Active Record | 18 | 16 of 18 |
| <a id="react-native"></a>react-native | [gitpoint/git-point](https://github.com/gitpoint/git-point/tree/3f01534440ab5bda689209f50b3e08891b3e87dd/) | React Native, React Navigation | 7 | 0 of 7 |
| <a id="react"></a>react | [gothinkster/react-redux-realworld-example-app](https://github.com/gothinkster/react-redux-realworld-example-app/tree/ee72eba4056392c95a27bc48d385d3f54ba38a18/) | React, React Router, Redux | 15 | 7 of 15 |
| <a id="remix"></a>remix | [remix-run/indie-stack](https://github.com/remix-run/indie-stack/tree/56abb93bf81f635b574d9ca23eed05602699458a/) | Remix, Prisma | 14 | 5 of 14 |
| <a id="sequelize"></a>sequelize | [sequelize/express-example](https://github.com/sequelize/express-example/tree/7304dc6ff4b842b06301d962bd0bcb07454042b8/) | Sequelize, Express | 7 | 1 of 7 |
| <a id="socketio"></a>socketio | [adrianhajdin/project_chat_application](https://github.com/adrianhajdin/project_chat_application/tree/c0b49d1e66cbe78d238419ed2746259ec84be8e8/) | Socket.IO, React | 8 | 7 of 8 |
| <a id="solidity"></a>solidity | [OpenZeppelin/openzeppelin-contracts](https://github.com/OpenZeppelin/openzeppelin-contracts/tree/2b7bc6f0a0e919d94291716647d6df32204ed40e/contracts/) | Solidity | 14 | built first |
| <a id="spring"></a>spring | [gothinkster/spring-boot-realworld-example-app](https://github.com/gothinkster/spring-boot-realworld-example-app/tree/ee17e31aafe733d98c4853c8b9a74d7f2f6c924a/) | Spring Boot, MyBatis | 11 | 11 of 11 |
| <a id="sveltekit"></a>sveltekit | [sveltejs/realworld](https://github.com/sveltejs/realworld/tree/df796708040f5200ec572b28ab7f88ecee5794dd/) | Svelte, SvelteKit | 11 | 8 of 11 |
| <a id="swiftui"></a>swiftui | [Dimillian/MovieSwiftUI](https://github.com/Dimillian/MovieSwiftUI/tree/72eb4ae7117fbf893be533c9a277c47a7287d87e/) | SwiftUI | 7 | 7 of 7 |
| <a id="tauri"></a>tauri | [lencx/ChatGPT](https://github.com/lencx/ChatGPT/tree/a6de9a8b61077fa63ad5c3ecbe2bc12e0cb4b4b9/) | Tauri | 9 | 4 of 9 |
| <a id="terraform"></a>terraform | [terraform-aws-modules/terraform-aws-vpc](https://github.com/terraform-aws-modules/terraform-aws-vpc/tree/de96717ffa9ef9315ea14687055c0d53f85db5c6/) | Terraform, GitHub Actions | 6 | 5 of 5 |
| <a id="trpc"></a>trpc | [trpc/examples-next-minimal-starter](https://github.com/trpc/examples-next-minimal-starter/tree/7be20192da3f20bc33ffa8d57698d644c242556b/) | tRPC, Next.js (app) | 8 | 3 of 8 |
| <a id="voting"></a>voting | [dockersamples/example-voting-app](https://github.com/dockersamples/example-voting-app/tree/63e9150ca17af4ed05880d4245e486481f73fcb4/) | Docker Compose, Kubernetes, Flask, Socket.IO | 10 | 10 of 10 |
| <a id="vue"></a>vue | [realworld-apps/vue-realworld-example-app](https://github.com/realworld-apps/vue-realworld-example-app/tree/d461064469586211b0d9c87457e47093e8e6116e/) | Vue, Vue Router, Vuex | 14 | 6 of 14 |
| <a id="websocket"></a>websocket | [gorilla/websocket](https://github.com/gorilla/websocket/tree/e064f32e3674d9d79a8fd417b5bc06fa5c6cad8f/examples/chat/) | WebSocket (Go and browser) | 6 | 4 of 6 |

54 projects with 610 statements. In the first run 333 of 552 held in the 50 projects that were not used for building.
<!-- /generated -->

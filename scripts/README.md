Scripts: local.py (run everything on a laptop with no AWS, see docs/LOCAL.md), seed.py --reset (demo data), race.py (two claims at once). The AWS ones ask for passwords at run time.
`java/LoopbackDynamo.java` starts DynamoDB Local on 127.0.0.1 only (used by local.py when Docker is not there).

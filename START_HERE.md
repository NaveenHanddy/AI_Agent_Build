# Start here
To install and run the finished Stage 1 app, follow docs/SETUP.md. The steps below are for building it with Claude Code.

1. Install Claude Code (follow the official docs at https://code.claude.com/docs) and sign in with your Pro account.
2. Unzip into an empty project folder. `.claude`, `.env.example` and `.gitignore` are hidden files.
3. Run `git init`, then `cp .env.example .env` and fill in your values.
4. Install Python, PostgreSQL, Redis, Node.js and Git.
5. Run `claude` in the folder.

## First prompt
> Read CLAUDE.md and docs/TASKS.md. Plan task 1 only. List the files you will create and ask me about anything unclear. Do not write code until I approve.

## For each later task
> Plan task N from docs/TASKS.md. After I approve, implement it with tests, run them, and tick the task.

## Pro plan tips
- Pro has a five-hour limit and a weekly limit, shared between Claude chat and Claude Code.
- Run `/usage` to check them, and `/clear` between tasks.
- If ANTHROPIC_API_KEY is set on your machine, Claude Code uses that key instead of your Pro subscription.
- The OpenAI key is for the app you are building and is separate from your Claude subscription.

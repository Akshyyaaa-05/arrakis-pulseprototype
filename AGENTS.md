# AGENTS.md — Arrakis Pulse

This file defines the permanent development rules, technical stack, and workflow for **Arrakis Pulse**. Every contributor and AI coding agent working in this repository must follow these instructions.

---

## Project Context

**Arrakis Pulse** is a **Desert Digital Twin and Resource Intelligence System**. It simulates a fictional desert environment, predicts environmental threats using simulation-based forecasting, optimizes spice extraction, calculates safe routes, manages water reserves, compares mission scenarios, and maintains a tamper-evident transaction ledger.

### Collaborator Profile & Goal
- The project author is a **first-year computer science student** building their **first hackathon project**.
- The AI agent may generate most of the code, **but the author must understand the architecture, backend logic, algorithms, and implementation well enough to explain and defend the project before hackathon judges**.
- Clarity, education, and disciplined incremental progress take priority over speed or clever shortcuts.

---

## Technical Stack

- **Backend:** Python and Flask
- **Frontend:** HTML, CSS, and vanilla JavaScript
- **Interactive Map:** SVG for the interactive 20×20 desert map
- **Visualizations:** Chart.js
- **Numerical Computation:** NumPy
- **Tabular Data:** Pandas (only where genuinely useful)
- **Persistence:** SQLite
- **Transaction Integrity:** SHA-256

---

## Permanent Development Rules

1. **Modular Monolith:** Use a modular monolithic architecture. Do not introduce microservices.
2. **Backend Ownership of Logic:** Keep simulation, optimization, pathfinding, and security logic in the Python backend.
3. **API-Driven Frontend:** The frontend must communicate with the backend through API endpoints. Do not duplicate backend algorithms in JavaScript.
4. **No Unapproved Frameworks:** Do not introduce React, TensorFlow, Kubernetes, or unnecessary frameworks without asking the user first.
5. **Honest Forecasting Claims:** Do not claim that fictional sandworm activity predictions are real-world machine learning predictions.
6. **Documented Assumptions:** All simulated data and assumptions must be clearly documented.
7. **Readable Code:** Write readable, beginner-friendly code with meaningful variable and function names.
8. **Purposeful Comments:** Add comments to explain non-obvious logic, not every single line.
9. **Explain Before Coding Algorithms:** Explain important algorithms and mathematical assumptions before implementing them.
10. **Incremental Milestones:** Implement one milestone at a time. Do not build the entire application in one attempt.
11. **Review Before Multi-File Edits:** Before modifying multiple files, explain the proposed changes and let the user review the implementation plan.
12. **Test After Backend Changes:** Run relevant tests after every meaningful backend change.
13. **Protect Working Code:** Do not silently remove existing functionality or overwrite working code.
14. **Justify Dependencies:** Do not add dependencies without explaining why they are needed.
15. **Consistent API Contracts:** Keep API contracts consistent between frontend and backend.
16. **Safety & Validation:** Add error handling and input validation.
17. **Maintain Documentation:** Maintain a `README.md` with setup instructions, architecture, and feature explanations.
18. **No Secrets:** Never commit secrets, passwords, API keys, or personal information.
19. **Preserve Existing Features:** Preserve existing working features when making improvements.

---

## Development Process

For every task or milestone, follow these steps in order:

1. **Explain Task & Approach:** First explain the task and the proposed approach.
2. **List Target Files:** Identify the files that need to be created or changed.
3. **Teach Key Concepts:** Explain the relevant technical concepts in beginner-friendly language.
4. **Await Approval:** Wait for user approval before major implementation.
5. **Build Smallest Complete Milestone:** Implement the smallest complete working milestone.
6. **Verify With Tests:** Run tests and report the exact results.
7. **Summarize & Hand Off Knowledge:** Explain what was built, how it works, and what the user should understand before moving on.

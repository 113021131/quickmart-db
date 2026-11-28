# Webpage (Stage 2, optional, extra points)

A Flask + MySQL webpage that runs on localhost. It will be built on the template from the 11/24 tutorial, which is not added yet.

Planned pages: Dashboard, Checkout (POS), Restock alerts, Reports, Bought together, Suppliers & members. Each page has a **Show SQL** button that displays the query behind it. See [docs/project-plan.md](../docs/project-plan.md).

## Database password

Never put your MySQL password in code that gets committed. Create a file `webapp/.env` (it is ignored by Git):

```
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your_password_here
DB_NAME=quickmart
```

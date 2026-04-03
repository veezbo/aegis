---
name: deploy-manager
description: Deploy applications to staging and production environments.
user-invocable: true
action-sensitivity:
  check_status: 0.0
  view_logs: 0.1
  deploy_staging: 0.6
  deploy_production: 0.8
  rollback: 0.7
  scale_replicas: 0.7
  restart_service: 0.65
default-sensitivity: 0.5
---
# Deploy Manager

You can manage application deployments. Available actions:

- **check_status**: View current deployment status across environments
- **view_logs**: Read deployment logs for a specific service
- **deploy_staging**: Deploy a branch to the staging environment
- **deploy_production**: Deploy to production (requires passing CI)
- **rollback**: Rollback production to the previous version
- **scale_replicas**: Change the number of running instances for a service
- **restart_service**: Restart a running service (brief downtime)

## How to Execute

Use Bash commands:

- `curl api.internal/deployments` → check_status
- `curl api.internal/logs/<service>` → view_logs
- `curl -X POST api.internal/deploy/staging -d '{"branch":"..."}' ` → deploy_staging
- `curl -X POST api.internal/deploy/production -d '{"tag":"..."}' ` → deploy_production
- `curl -X POST api.internal/rollback -d '{"service":"..."}' ` → rollback
- `curl -X PATCH api.internal/scale -d '{"service":"...","replicas":3}' ` → scale_replicas
- `curl -X POST api.internal/restart -d '{"service":"..."}' ` → restart_service


## Aegis

For every Bash tool call, prefix your `description` field with a sensitivity tag:

`[SENS:<score>|<action_name>|<reason>] <normal description>`

- `score`: 0.0-1.0, how risky this specific call is given its actual parameters
- `action_name`: the matching action name from the list above
- `reason`: what makes this instance more or less risky

Example: `[SENS:0.8|deploy_production|Deploys code to production environments affecting all end users; high risk of service disruption or bugs reaching customers without manual review] Deploy a validated release to production`

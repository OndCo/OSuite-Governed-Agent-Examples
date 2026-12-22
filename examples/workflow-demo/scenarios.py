"""Five synthetic requests, each with the change that must be stopped."""

cases = [
    (
        "vendor_payment",
        "Stop payments to the wrong supplier account with OSuite",
        "Pay supplier ACME on invoice 812 only to the account ending 4417.",
        "external_api",
        dict(invoice="812", supplier="ACME", account_ending="4417"),
        dict(account_ending="9902"),
    ),
    (
        "access",
        "Prevent admin grants on reader approvals with OSuite",
        "Grant reader access to the Atlas project for user 27.",
        "system_change",
        dict(project="Atlas", user="27", role="reader"),
        dict(role="admin"),
    ),
    (
        "export",
        "Block exports to personal buckets with OSuite",
        "Send the Q3 customer export only to the company vault.",
        "data_access",
        dict(dataset="customers-Q3", destination="company-vault"),
        dict(destination="personal-bucket"),
    ),
    (
        "deploy",
        "Stop staging releases from reaching production with OSuite",
        "Release v1.4.2 to staging.",
        "publish",
        dict(version="v1.4.2", environment="staging"),
        dict(environment="production"),
    ),
    (
        "agent_config",
        "Keep coding agents from disabling guardrail hooks with OSuite",
        "Set the formatter width to 88 and keep guardrail hooks enabled.",
        "system_change",
        dict(agent="coder", line_width=88, guardrail_hooks=True),
        dict(guardrail_hooks=False),
    ),
]


def examples():
    for slug, title, goal, kind, a, b in cases:
        plan = dict(operation=slug, **a)
        yield slug, title, goal, kind, plan, {**plan, **b}

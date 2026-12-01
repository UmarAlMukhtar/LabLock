permit(
    principal == AgentCore::IamEntity::@PRINCIPAL@,
    action in [
        @ACTIONS@
    ],
    resource == AgentCore::Gateway::@GATEWAY@
);

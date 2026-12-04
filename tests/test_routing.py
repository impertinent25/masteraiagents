from app.squads import route_objective

def test_devops_routes():
    assert route_objective("Investigar deploy no Kubernetes").id == "devops_aiops"

def test_mcp_routes():
    assert route_objective("Criar servidor MCP para CRM").id == "mcp"

def test_default_routes_to_agents():
    assert route_objective("Organizar tarefa complexa").id == "agents"

// The AI model used by Archmorph. Sign-in is by Microsoft Entra ID only; there are no keys.
// Deploy: az deployment group create -g <group> -f infra/model.bicep -p principalId=<id> alertEmail=<address>

@description('Who may call the model: the object ID of a user or managed identity.')
param principalId string

@allowed(['User', 'ServicePrincipal'])
param principalType string = 'User'

param alertEmail string
param location string = resourceGroup().location
param name string = 'archmorph-${uniqueString(resourceGroup().id)}'

@description('Thousands of tokens per minute. This also limits how fast money can be spent.')
param capacity int = 60

@description('First day of the month in which the budget starts.')
param budgetStart string = '${utcNow('yyyy-MM')}-01'

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: name
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: name
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

// The deployment is named after its role, not the model, so that the model can change without code changes.
resource capture 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: 'capture'
  // Data zone: prompts are processed in the EU when the account is in an EU region.
  sku: { name: 'DataZoneStandard', capacity: capacity }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-6.2-sol', version: '2026-11-17' }
    versionUpgradeOption: 'NoAutoUpgrade'
  }
}

resource openAiUser 'Microsoft.Authorization/roleDefinitions@2022-04-01' existing = {
  scope: subscription()
  name: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd' // Cognitive Services OpenAI User
}

resource access 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: account
  name: guid(account.id, principalId, openAiUser.id)
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: openAiUser.id
  }
}

// Sends email. It does not stop spending.
resource budget 'Microsoft.Consumption/budgets@2024-08-01' = {
  name: 'archmorph-monthly'
  properties: {
    category: 'Cost'
    amount: 50
    timeGrain: 'Monthly'
    timePeriod: { startDate: budgetStart }
    notifications: {
      half: { enabled: true, operator: 'GreaterThan', threshold: 50, contactEmails: [alertEmail] }
      all: { enabled: true, operator: 'GreaterThan', threshold: 100, contactEmails: [alertEmail] }
    }
  }
}

output endpoint string = 'https://${name}.openai.azure.com/openai/v1/'
output deployment string = capture.name

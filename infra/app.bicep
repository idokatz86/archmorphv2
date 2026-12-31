// Archmorph as one container. Azure asks for a GitHub sign-in, and the app lets in only the listed accounts.
// Deploy after model.bicep. README.md has the command. The deploy workflow then replaces the placeholder image.

param location string = resourceGroup().location

@description('Region of the app itself. Sweden Central had no capacity for new environments on 27 December 2026.')
param appLocation string = 'northeurope'

@description('Name of the account created by model.bicep.')
param modelAccount string

@description('Client ID of the GitHub App used for sign-in.')
param signInClientId string

@secure()
param signInClientSecret string

@description('Numeric GitHub IDs of the people who may open the app. Any GitHub account can sign in, so the app checks this list.')
@minLength(1)
param allowedUserIds array

@description('Current image. The deploy workflow changes it, so pass the running one when you deploy this file again.')
param image string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('Subject of the GitHub Actions token that may deploy.')
param githubSubject string

@description('Shared token budget for the preview per UTC day.')
@minValue(1)
param dailyTokens int = 600000

var suffix = uniqueString(resourceGroup().id)
var appName = 'archmorph'
var host = '${appName}.${environment.properties.defaultDomain}'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'archmorph-logs'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.1') }
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'archmorph${suffix}'
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

// What the running app may do: pull its image, call the model and update the token ledger.
resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'archmorph-app'
  location: location
}

// What the deploy workflow may do: push an image and update this one app.
resource deployIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'archmorph-deploy'
  location: location

  resource github 'federatedIdentityCredentials' = {
    name: 'github'
    properties: {
      issuer: 'https://token.actions.githubusercontent.com'
      subject: githubSubject
      audiences: ['api://AzureADTokenExchange']
    }
  }
}

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: 'archmorph-env'
  location: appLocation
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource model 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: modelAccount
}

resource usageStorage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'archusage${suffix}'
  location: appLocation
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
  }
}

resource usageBlobs 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: usageStorage
  name: 'default'
}

resource usageContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: usageBlobs
  name: 'usage'
  properties: { publicAccess: 'None' }
}

resource usageRetention 'Microsoft.Storage/storageAccounts/managementPolicies@2023-05-01' = {
  parent: usageStorage
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          name: 'delete-old-daily-ledgers'
          enabled: true
          type: 'Lifecycle'
          definition: {
            filters: { blobTypes: ['blockBlob'], prefixMatch: ['${usageContainer.name}/daily-'] }
            actions: { baseBlob: { delete: { daysAfterModificationGreaterThan: 30 } } }
          }
        }
      ]
    }
  }
}

resource usageRole 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, 'archmorph-usage-blob-rw')
  properties: {
    roleName: 'Archmorph daily usage blob read/write (${suffix})'
    description: 'Read and write the daily token ledger without deleting blobs or managing containers.'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [
      {
        actions: []
        notActions: []
        dataActions: [
          'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'
          'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'
        ]
        notDataActions: []
      }
    ]
  }
}

resource updateUsage 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: usageContainer
  name: guid(usageContainer.id, appIdentity.id, usageRole.id)
  properties: {
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: usageRole.id
  }
}

resource app 'Microsoft.App/containerApps@2025-01-01' = {
  name: appName
  location: appLocation
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${appIdentity.id}': {} }
  }
  properties: {
    environmentId: environment.id
    configuration: {
      secrets: [{ name: 'github-sign-in', value: signInClientSecret }]
      registries: [{ server: registry.properties.loginServer, identity: appIdentity.id }]
      ingress: {
        external: true
        targetPort: 8000
        allowInsecure: false
      }
    }
    template: {
      containers: [
        {
          name: 'app'
          image: image
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'ARCHMORPH_MODEL_ENDPOINT', value: 'https://${modelAccount}.openai.azure.com/openai/v1/' }
            { name: 'ARCHMORPH_DAILY_TOKENS', value: string(dailyTokens) }
            { name: 'ARCHMORPH_USAGE_BLOB', value: '${usageStorage.properties.primaryEndpoints.blob}${usageContainer.name}/daily' }
            { name: 'AZURE_CLIENT_ID', value: appIdentity.properties.clientId }
            { name: 'MCP_ALLOWED_HOSTS', value: host }
            { name: 'A2A_PUBLIC_URL', value: 'https://${host}' }
            { name: 'ARCHMORPH_ALLOWED_USER_IDS', value: join(allowedUserIds, ',') }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 2 }
    }
  }
  dependsOn: [pull, updateUsage]
}

resource signIn 'Microsoft.App/containerApps/authConfigs@2025-01-01' = {
  parent: app
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'github'
    }
    identityProviders: {
      gitHub: {
        enabled: true
        registration: { clientId: signInClientId, clientSecretSettingName: 'github-sign-in' }
      }
    }
  }
}

var roles = {
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  acrPush: '8311e382-0749-4cb8-b61a-304f252e45ec'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  containerAppsContributor: '358470bc-b998-42bd-ab17-a7e34c199c0f'
  managedIdentityOperator: 'f1a07417-d97a-45cb-824c-7a7467783830'
}

func roleId(id string) string => subscriptionResourceId('Microsoft.Authorization/roleDefinitions', id)

resource pull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, appIdentity.id, roles.acrPull)
  properties: {
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleId(roles.acrPull)
  }
}

resource callModel 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: model
  name: guid(model.id, appIdentity.id, roles.openAiUser)
  properties: {
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleId(roles.openAiUser)
  }
}

resource push 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, deployIdentity.id, roles.acrPush)
  properties: {
    principalId: deployIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleId(roles.acrPush)
  }
}

resource update 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: app
  name: guid(app.id, deployIdentity.id, roles.containerAppsContributor)
  properties: {
    principalId: deployIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleId(roles.containerAppsContributor)
  }
}

// Updating an app that uses an identity needs permission to assign that identity.
resource assign 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: appIdentity
  name: guid(appIdentity.id, deployIdentity.id, roles.managedIdentityOperator)
  properties: {
    principalId: deployIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleId(roles.managedIdentityOperator)
  }
}

output url string = 'https://${host}'
output registry string = registry.properties.loginServer
output deployClientId string = deployIdentity.properties.clientId

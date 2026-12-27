// Archmorph as one container. Azure checks the Microsoft sign-in before any request reaches the app.
// Deploy after model.bicep. README.md has the command. The deploy workflow then replaces the placeholder image.

param location string = resourceGroup().location

@description('Region of the app itself. Sweden Central had no capacity for new environments on 27 December 2026.')
param appLocation string = 'northeurope'

@description('Name of the account created by model.bicep.')
param modelAccount string

@description('Client ID of the Entra app registration used for sign-in.')
param signInClientId string

@description('Object IDs of the people who may open the app. An empty list would let in the whole tenant.')
@minLength(1)
param allowedUserIds array

@description('Current image. The deploy workflow changes it, so pass the running one when you deploy this file again.')
param image string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('Subject of the GitHub Actions token that may deploy.')
param githubSubject string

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

// What the running app may do: pull its image and call the model.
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
            { name: 'AZURE_CLIENT_ID', value: appIdentity.properties.clientId }
            { name: 'MCP_ALLOWED_HOSTS', value: host }
            { name: 'A2A_PUBLIC_URL', value: 'https://${host}' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 2 }
    }
  }
  dependsOn: [pull]
}

// No client secret: the sign-in page returns an ID token directly.
resource signIn 'Microsoft.App/containerApps/authConfigs@2025-01-01' = {
  parent: app
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: signInClientId
          openIdIssuer: '${az.environment().authentication.loginEndpoint}${tenant().tenantId}/v2.0'
        }
        validation: {
          allowedAudiences: [signInClientId]
          defaultAuthorizationPolicy: {
            allowedPrincipals: { identities: allowedUserIds }
          }
        }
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

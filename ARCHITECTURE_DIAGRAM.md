# ContentPub Architecture Diagrams

These diagrams can be rendered in GitHub, VS Code with Mermaid extension, or any Mermaid-compatible viewer.

## High-Level Architecture

```mermaid
flowchart TB
    subgraph Clients["🌐 Clients"]
        Web["Web Browser"]
        Mobile["Mobile App"]
        API["API Consumer"]
    end

    subgraph AWS["☁️ AWS Cloud"]
        subgraph Edge["Edge Services"]
            APIG["API Gateway<br/>(REST + HTTP)"]
            Cognito["Amazon Cognito<br/>(User Auth)"]
        end

        subgraph Compute["⚡ Serverless Compute"]
            Layer["Lambda Layer<br/>(Shared Deps)"]
            L1["Products<br/>Lambda"]
            L2["Courses<br/>Lambda"]
            L3["Contents<br/>Lambda"]
            L4["Memberships<br/>Lambda"]
            L5["Coupons<br/>Lambda"]
            L6["Purchases<br/>Lambda"]
            L7["User<br/>Lambda"]
            L8["Uploads<br/>Lambda"]
            L9["Signed URL<br/>Lambda"]
        end

        subgraph VPC["🔒 VPC (10.0.0.0/16)"]
            subgraph Public["Public Subnets"]
                NAT["NAT Gateway"]
                IGW["Internet Gateway"]
            end
            
            subgraph Private["Private Subnets"]
                Proxy["RDS Proxy"]
                Aurora["Aurora Serverless v2<br/>PostgreSQL"]
                VPCe["VPC Endpoints<br/>(S3, Secrets Manager)"]
            end
        end

        subgraph Storage["📦 Storage"]
            S3Pub["S3 Public Bucket<br/>(Assets)"]
            S3Priv["S3 Private Bucket<br/>(Protected Content)"]
            Secrets["Secrets Manager<br/>(DB Credentials)"]
        end
    end

    Clients --> APIG
    APIG <--> Cognito
    APIG --> Compute
    
    L1 & L2 & L3 & L4 & L5 & L6 & L7 --> Layer
    Compute --> Proxy
    Proxy --> Aurora
    
    L8 & L9 --> S3Pub
    L8 & L9 --> S3Priv
    
    Compute --> VPCe
    VPCe --> Secrets
    
    Private --> NAT
    NAT --> IGW
    IGW --> Clients
```

## API Route Architecture

```mermaid
flowchart LR
    subgraph Public["🌍 Public Routes (No Auth)"]
        direction TB
        P1["GET /products"]
        P2["GET /products/{id}"]
        P3["GET /courses"]
        P4["GET /courses/{id}"]
        P5["GET /contents"]
        P6["GET /contents/{id}"]
        P7["GET /memberships"]
        P8["GET /memberships/{id}"]
        P9["GET /coupons/{code}"]
    end

    subgraph User["👤 User Routes (Auth Required)"]
        direction TB
        U1["GET /user/purchases"]
        U2["GET /user/memberships"]
        U3["GET /user/access/{id}"]
        U4["GET /user/progress"]
        U5["PUT /user/progress/{id}"]
    end

    subgraph Admin["🔐 Admin Routes (Admin Only)"]
        direction TB
        A1["CRUD /admin/products"]
        A2["CRUD /admin/courses"]
        A3["CRUD /admin/contents"]
        A4["CRUD /admin/memberships"]
        A5["CRUD /admin/coupons"]
        A6["CRUD /admin/uploads"]
        A7["GET /admin/purchases"]
    end

    Client["Client"] --> APIG["API Gateway"]
    
    APIG --> Public
    APIG --> Cognito["Cognito<br/>Auth"]
    Cognito --> User
    Cognito --> Admin
```

## Database Schema Relationships

```mermaid
erDiagram
    APPLICATIONS ||--o{ PRODUCTS : "has"
    APPLICATIONS ||--o{ MEMBERSHIPS : "has"
    APPLICATIONS ||--o{ CONTENTS : "has"
    
    USERS ||--o{ ADMINS : "can be"
    USERS ||--o{ PURCHASES : "makes"
    USERS ||--o{ USER_MEMBERSHIPS : "has"
    USERS ||--o{ USER_CONTENT_PROGRESS : "tracks"
    
    PRODUCTS ||--o{ PRODUCT_PRICES : "has"
    PRODUCTS ||--o{ PRODUCT_CONTENTS : "contains"
    PRODUCTS ||--o{ PURCHASES : "purchased in"
    
    CONTENTS ||--o{ PRODUCT_CONTENTS : "belongs to"
    CONTENTS ||--o{ COURSES : "extends to"
    CONTENTS ||--o{ COURSE_CURRICULUM : "part of"
    CONTENTS ||--o{ USER_CONTENT_PROGRESS : "tracked in"
    
    COURSES ||--o{ COURSE_CURRICULUM : "has"
    
    MEMBERSHIPS ||--o{ MEMBERSHIP_PRICES : "has"
    MEMBERSHIPS ||--o{ MEMBERSHIP_PRODUCTS : "includes"
    MEMBERSHIPS ||--o{ USER_MEMBERSHIPS : "subscribed via"
    MEMBERSHIPS ||--o{ PURCHASES : "purchased in"
    
    COUPONS ||--o{ PURCHASES : "applied to"
    
    USERS {
        uuid id PK
        string email UK
        string name
        timestamp created_at
    }
    
    APPLICATIONS {
        uuid id PK
        string name
        string slug UK
        string status
    }
    
    PRODUCTS {
        uuid id PK
        uuid application_id FK
        string name
        string slug UK
        string status
    }
    
    CONTENTS {
        uuid id PK
        uuid application_id FK
        string type
        string title
        jsonb metadata
    }
    
    MEMBERSHIPS {
        uuid id PK
        uuid application_id FK
        string name
        string slug UK
        string status
    }
    
    PURCHASES {
        uuid id PK
        uuid user_id FK
        uuid product_id FK
        uuid membership_id FK
        decimal amount_paid
        string status
    }
```

## VPC Network Architecture

```mermaid
flowchart TB
    subgraph Internet["🌐 Internet"]
        Client["Clients"]
    end
    
    subgraph VPC["VPC: 10.0.0.0/16"]
        subgraph AZ1["Availability Zone 1"]
            subgraph Pub1["Public Subnet<br/>10.0.0.0/20"]
                NAT1["NAT Gateway"]
            end
            subgraph Priv1["Private Subnet<br/>10.0.32.0/20"]
                Lambda1["Lambda ENI"]
                Aurora1["Aurora Instance"]
            end
        end
        
        subgraph AZ2["Availability Zone 2"]
            subgraph Pub2["Public Subnet<br/>10.0.16.0/20"]
                Reserved["(Reserved)"]
            end
            subgraph Priv2["Private Subnet<br/>10.0.48.0/20"]
                Lambda2["Lambda ENI"]
                Aurora2["Aurora (Standby)"]
            end
        end
        
        IGW["Internet Gateway"]
        RDSProxy["RDS Proxy"]
        
        subgraph Endpoints["VPC Endpoints"]
            S3E["S3 Gateway<br/>Endpoint"]
            SME["Secrets Manager<br/>Interface Endpoint"]
        end
    end
    
    Client <--> IGW
    IGW <--> Pub1 & Pub2
    NAT1 <--> IGW
    
    Lambda1 & Lambda2 --> NAT1
    Lambda1 & Lambda2 --> RDSProxy
    RDSProxy --> Aurora1 & Aurora2
    
    Lambda1 & Lambda2 --> S3E
    Lambda1 & Lambda2 --> SME
```

## Lambda Execution Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant AG as API Gateway
    participant CG as Cognito
    participant L as Lambda
    participant SM as Secrets Manager
    participant RP as RDS Proxy
    participant DB as Aurora PostgreSQL

    C->>AG: HTTP Request + JWT Token
    AG->>CG: Validate JWT
    CG-->>AG: Token Valid + User Claims
    AG->>L: Invoke Lambda
    
    Note over L: Cold Start (if needed)
    L->>SM: Get DB Credentials
    SM-->>L: Return Secret
    
    L->>RP: SQL Query
    RP->>DB: Execute Query
    DB-->>RP: Results
    RP-->>L: Results
    
    L-->>AG: JSON Response
    AG-->>C: HTTP Response
```

## Multi-Tenant Data Flow

```mermaid
flowchart LR
    subgraph Request["Incoming Request"]
        Header["x-application-id: app123"]
        JWT["JWT Token"]
    end
    
    subgraph Validation["🔍 Validation"]
        V1["Extract app ID<br/>from header"]
        V2["Validate JWT"]
        V3["Check user is<br/>app admin"]
    end
    
    subgraph Query["📊 Database Query"]
        Q1["Add WHERE<br/>application_id = ?"]
        Q2["Execute Query"]
    end
    
    subgraph Response["✅ Response"]
        R1["Filtered Results"]
    end
    
    Request --> Validation
    Validation --> Query
    Query --> Response
    
    Header --> V1
    JWT --> V2
    V1 & V2 --> V3
    V3 --> Q1
    Q1 --> Q2
    Q2 --> R1
```

## Security Layers

```mermaid
flowchart TB
    subgraph L1["Layer 1: Network Security"]
        VPC["VPC Isolation"]
        SG["Security Groups"]
        NACL["Network ACLs"]
        VPCe["VPC Endpoints"]
    end
    
    subgraph L2["Layer 2: Authentication"]
        Cognito["Cognito User Pool"]
        JWT["JWT Validation"]
        MFA["Optional MFA"]
    end
    
    subgraph L3["Layer 3: Authorization"]
        AppAdmin["Application Admin Check"]
        MultiTenant["Multi-tenant Isolation"]
        RBAC["Role-based Access"]
    end
    
    subgraph L4["Layer 4: Data Protection"]
        Encryption["AES-256 Encryption"]
        Secrets["Secrets Manager"]
        SignedURLs["S3 Signed URLs"]
    end
    
    subgraph L5["Layer 5: Audit"]
        CloudWatch["CloudWatch Logs"]
        QueryLogs["Aurora Query Logs"]
        APILogs["API Gateway Logs"]
    end
    
    L1 --> L2 --> L3 --> L4 --> L5
```

---

## Rendering These Diagrams

### GitHub
GitHub automatically renders Mermaid diagrams in markdown files.

### VS Code
Install the "Markdown Preview Mermaid Support" extension.

### Online
Use [Mermaid Live Editor](https://mermaid.live/) to edit and export diagrams.

### Export to Image
```bash
# Install mermaid-cli
npm install -g @mermaid-js/mermaid-cli

# Convert to PNG
mmdc -i ARCHITECTURE_DIAGRAM.md -o architecture.png
```


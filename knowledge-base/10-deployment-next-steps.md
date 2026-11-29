# 10 — What we would do with more time: company deployment

An engineer should be able to deploy Nothing Notes to company infrastructure
without copying their personal AWS keys into a container. The goal is a
private bucket, a narrowly scoped application role, and documented settings
that make the same deployment reproducible in staging and production.

## Today vs. a production deployment

Today, [Compose](./08-local-stack.md) starts local MinIO. The API uses an
S3-compatible client with an endpoint and explicit credentials; it does not
load a task or pod role automatically. The checked-in
[`api/.env.example`](../api/.env.example) documents settings for a direct API
run, not a production deployment profile. The following is proposed work.

```mermaid
flowchart LR
    Engineer["Engineer"] -->|"Sign in"| Identity["IAM Identity Center"]
    Identity -->|"Temporary human access"| Deploy["Deploy or troubleshoot"]
    Employee["Employee"] -->|"Sign in"| Identity
    Identity -->|"Employee single sign-on"| App["Nothing Notes"]
    API["FastAPI container"] -->|"Request temporary credentials"| Role["Task or pod IAM role"]
    Role -->|"Short-lived credentials"| API
    API -->|"Read and write approved note objects"| Bucket[("Private S3 bucket")]
```

1. **Make the storage backend configurable.** Keep MinIO for local work. Add a
   production storage option with an explicit bucket and AWS region (and an
   optional endpoint for compatible stores). Use an AWS SDK with its default
   credential provider chain in the AWS path. Provision the private bucket
   outside the app, block public access, and give the app role only the object
   permissions it needs under `notes/`. Keep image URLs pointing at the API so
   it can still check note permissions before serving bytes.
2. **Give the running container its own identity.** On ECS, attach an
   [IAM task role](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-iam-roles.html)
   to the API task. On EKS, use
   [Pod Identity](https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html)
   (or the company's existing IAM roles for service accounts setup). The SDK
   obtains and refreshes temporary role credentials; no static AWS access keys
   in images, env files, or shared volumes. Engineers use IAM Identity Center
   (AWS SSO) to deploy and troubleshoot. Employee sign-in to Nothing Notes
   would need its own integration; note access would still depend on team
   membership in the app.
3. **Put settings in the ECS task definition.** Set ordinary values such as
   bucket, region, and ClickHouse host directly. Store the JWT signing key and
   database credentials as encrypted values in AWS Systems Manager Parameter
   Store and reference the parameters from the task definition's `secrets`
   field. Fail startup if required production settings are missing.
4. **Prove the deployment in staging.** Run a smoke test that uploads and
   reads through the API using only the workload role. Confirm the bucket is
   not public, the role cannot reach unrelated buckets or prefixes, and
   removing team access blocks existing image links. Test backup and restore
   across ClickHouse and S3 so old revisions still open with their images.

#!/usr/bin/env bash
# FaceAttendance - Week 1 infrastructure tests. Run in AWS CloudShell.
set -u
set -o pipefail
export AWS_PAGER=""
REGION=us-east-1
IMAGES=face-attendance-images-hcmute
WEB=face-attendance-web-hcmute
KMS=alias/face-attendance-key
STUDENTS=FaceAttendance-Students
RECORDS=FaceAttendance-Records
PROJECT=FaceAttendance
OWNER=24110184-24110196

command -v aws >/dev/null && command -v jq >/dev/null || { echo 'AWS CLI and jq are required.'; exit 2; }
TMP=$(mktemp -d) || exit 2
trap 'rm -rf -- "$TMP"' EXIT
RUN_ID="TEST-$(date -u +%Y%m%dT%H%M%S)-$$-$RANDOM"
PASS=0; FAIL=0; BLOCKED=0
awsr() { aws --region "$REGION" "$@"; }
# API errors are not evidence that a configuration is wrong.
fetch() {
    if awsr "$@" --output json > "$TMP/result.json" 2> "$TMP/error"; then
        cat "$TMP/result.json"
    else
        cat "$TMP/error" >&2
        return 2
    fi
}
run() {
    local name=$1 rc=0; shift
    printf '\n--- %s ---\n' "$name"
    "$@" || rc=$?
    case "$rc" in
        0) echo "[PASS] $name"; PASS=$((PASS+1));;
        1) echo "[FAIL] $name"; FAIL=$((FAIL+1));;
        *) echo "[BLOCKED] $name (API error or prerequisite unavailable)"; BLOCKED=$((BLOCKED+1));;
    esac
}
check_iam() {
    local d p
    d=$(fetch iam get-role --role-name LabRole) || return 2
    p=$(fetch iam list-attached-role-policies --role-name LabRole) || return 2
    jq '{RoleName:.Role.RoleName,TrustPolicy:.Role.AssumeRolePolicyDocument}' <<< "$d"
    jq '.AttachedPolicies | map(.PolicyName)' <<< "$p"
    jq -e '.Role.RoleName == "LabRole"' <<< "$d" >/dev/null
}
check_buckets() {
    local b d bad=0
    for b in "$IMAGES" "$WEB"; do
        d=$(fetch s3api get-bucket-location --bucket "$b") || return 2
        echo "$b: $(jq -r '.LocationConstraint // "us-east-1"' <<< "$d")"
        jq -e '(.LocationConstraint == null or .LocationConstraint == "us-east-1")' <<< "$d" >/dev/null || bad=1
    done
    return "$bad"
}
check_folders() {
    local d prefix bad=0
    for prefix in enroll/ uploads/class-01/ uploads/class-02/ uploads/class-03/; do
        d=$(fetch s3api list-objects-v2 --bucket "$IMAGES" --prefix "$prefix" --max-items 1) || return 2
        if jq -e '(.Contents // []) | length > 0' <<< "$d" >/dev/null; then
            echo "Found: $prefix"
        else
            echo "Missing: $prefix"; bad=1
        fi
    done
    return "$bad"
}
check_s3_security() {
    local b d e bad=0
    for b in "$IMAGES" "$WEB"; do
        echo "$b"
        d=$(fetch s3api get-public-access-block --bucket "$b") || return 2
        e=$(fetch s3api get-bucket-encryption --bucket "$b") || return 2
        jq '.PublicAccessBlockConfiguration' <<< "$d"
        jq '.ServerSideEncryptionConfiguration.Rules' <<< "$e"
        jq -e '.PublicAccessBlockConfiguration | .BlockPublicAcls and .IgnorePublicAcls and .BlockPublicPolicy and .RestrictPublicBuckets' <<< "$d" >/dev/null || bad=1
        jq -e '.ServerSideEncryptionConfiguration.Rules | any(.ApplyServerSideEncryptionByDefault.SSEAlgorithm == "AES256")' <<< "$e" >/dev/null || bad=1
    done
    return "$bad"
}
check_s3_io() (
    local b key uploaded=0 rc=0
    # Keep test objects outside the attendance and enrollment event prefixes.
    b="$IMAGES"; key="test/$RUN_ID.txt"
    trap 'if (( uploaded )); then awsr s3api delete-object --bucket "$b" --key "$key" >/dev/null || echo "Cleanup required: s3://$b/$key" >&2; fi' EXIT
    printf 'FaceAttendance test %s\n' "$RUN_ID" > "$TMP/input.txt"
    awsr s3api put-object --bucket "$b" --key "$key" --body "$TMP/input.txt" --if-none-match '*' >/dev/null || return 2
    uploaded=1
    awsr s3api get-object --bucket "$b" --key "$key" "$TMP/download.txt" >/dev/null || return 2
    cmp -s "$TMP/input.txt" "$TMP/download.txt" || rc=1
    awsr s3api delete-object --bucket "$b" --key "$key" >/dev/null || return 2
    uploaded=0
    local d
    d=$(fetch s3api list-objects-v2 --bucket "$b" --prefix "$key") || return 2
    jq -e --arg k "$key" 'all((.Contents // [])[]; .Key != $k)' <<< "$d" >/dev/null || rc=1
    echo "Upload / download comparison / delete: $key"
    return "$rc"
)
check_tag_json() {
    jq -e --arg p "$PROJECT" --arg o "$OWNER" '(.TagSet // .Tags // []) | map({key:(.Key // .TagKey),value:(.Value // .TagValue)}) | (any(.key == "Project" and .value == $p) and any(.key == "Owner" and .value == $o))' >/dev/null
}
check_tags() {
    local b d t arn bad=0
    for b in "$IMAGES" "$WEB"; do
        d=$(fetch s3api get-bucket-tagging --bucket "$b") || return 2
        echo "$b: $(jq -c '.TagSet' <<< "$d")"
        check_tag_json <<< "$d" || bad=1
    done
    d=$(fetch kms describe-key --key-id "$KMS") || return 2
    arn=$(jq -r '.KeyMetadata.KeyId' <<< "$d")
    d=$(fetch kms list-resource-tags --key-id "$arn") || return 2
    echo "KMS: $(jq -c '.Tags' <<< "$d")"
    check_tag_json <<< "$d" || bad=1
    for t in "$STUDENTS" "$RECORDS"; do
        d=$(fetch dynamodb describe-table --table-name "$t") || return 2
        arn=$(jq -r '.Table.TableArn' <<< "$d")
        d=$(fetch dynamodb list-tags-of-resource --resource-arn "$arn") || return 2
        echo "$t: $(jq -c '.Tags' <<< "$d")"
        check_tag_json <<< "$d" || bad=1
    done
    return "$bad"
}
check_kms() {
    local d
    d=$(fetch kms describe-key --key-id "$KMS") || return 2
    jq '.KeyMetadata | {KeyState,KeyManager,KeySpec,KeyUsage,Origin}' <<< "$d"
    jq -e '.KeyMetadata | .KeyState == "Enabled" and .KeyManager == "CUSTOMER" and .KeySpec == "SYMMETRIC_DEFAULT" and .KeyUsage == "ENCRYPT_DECRYPT" and .Origin == "AWS_KMS"' <<< "$d" >/dev/null
}
check_kms_crypto() {
    local d
    printf 'FaceAttendance KMS test %s\n' "$RUN_ID" > "$TMP/plain"
    d=$(fetch kms encrypt --key-id "$KMS" --plaintext "fileb://$TMP/plain") || return 2
    jq -r '.CiphertextBlob' <<< "$d" | base64 -d > "$TMP/cipher" || return 1
    d=$(fetch kms decrypt --key-id "$KMS" --ciphertext-blob "fileb://$TMP/cipher") || return 2
    jq -r '.Plaintext' <<< "$d" | base64 -d > "$TMP/decrypted" || return 1
    cmp -s "$TMP/plain" "$TMP/decrypted" || return 1
    echo 'Original and decrypted content match.'
}
check_db_schema() {
    local t d pk sk bad=0
    for t in "$STUDENTS" "$RECORDS"; do
        if [[ "$t" == "$STUDENTS" ]]; then pk=student_id; sk=collection_id; else pk=session_key; sk=student_id; fi
        d=$(fetch dynamodb describe-table --table-name "$t") || return 2
        jq '.Table | {TableName,TableStatus,KeySchema,AttributeDefinitions,BillingModeSummary}' <<< "$d"
        jq -e --arg pk "$pk" --arg sk "$sk" '.Table | .TableStatus == "ACTIVE" and (.KeySchema | length == 2 and any(.AttributeName == $pk and .KeyType == "HASH") and any(.AttributeName == $sk and .KeyType == "RANGE")) and (.AttributeDefinitions | any(.AttributeName == $pk and .AttributeType == "S") and any(.AttributeName == $sk and .AttributeType == "S")) and .BillingModeSummary.BillingMode == "PAY_PER_REQUEST"' <<< "$d" >/dev/null || bad=1
    done
    return "$bad"
}
check_db_kms() {
    local t d arn bad=0
    d=$(fetch kms describe-key --key-id "$KMS") || return 2
    arn=$(jq -r '.KeyMetadata.Arn' <<< "$d")
    jq -e '.KeyMetadata.KeyManager == "CUSTOMER" and .KeyMetadata.KeyState == "Enabled"' <<< "$d" >/dev/null || return 1
    for t in "$STUDENTS" "$RECORDS"; do
        d=$(fetch dynamodb describe-table --table-name "$t") || return 2
        echo "$t: $(jq -c '.Table.SSEDescription' <<< "$d")"
        jq -e --arg arn "$arn" '.Table.SSEDescription | .Status == "ENABLED" and .SSEType == "KMS" and .KMSMasterKeyArn == $arn' <<< "$d" >/dev/null || bad=1
    done
    return "$bad"
}
check_pitr() {
    local t d bad=0
    for t in "$STUDENTS" "$RECORDS"; do
        d=$(fetch dynamodb describe-continuous-backups --table-name "$t") || return 2
        echo "$t: $(jq -c '.ContinuousBackupsDescription.PointInTimeRecoveryDescription' <<< "$d")"
        jq -e '.ContinuousBackupsDescription.PointInTimeRecoveryDescription.PointInTimeRecoveryStatus == "ENABLED"' <<< "$d" >/dev/null || bad=1
    done
    return "$bad"
}
check_db_io() (
    local t pk sk pv sv key item d created=0 rc=0
    # A conditional put prevents overwriting existing records. Cleanup targets only this run's keys.
    trap 'if (( created )); then awsr dynamodb delete-item --table-name "$t" --key "$key" >/dev/null || echo "Cleanup required: $t $key" >&2; fi' EXIT
    for t in "$STUDENTS" "$RECORDS"; do
        if [[ "$t" == "$STUDENTS" ]]; then
            pk=student_id; sk=collection_id; pv="$RUN_ID"; sv=class-01
        else
            pk=session_key; sk=student_id; pv="TEST-SESSION-$RUN_ID"; sv="$RUN_ID"
        fi
        key=$(jq -nc --arg pk "$pk" --arg sk "$sk" --arg pv "$pv" --arg sv "$sv" '{($pk):{S:$pv},($sk):{S:$sv}}')
        if [[ "$t" == "$STUDENTS" ]]; then
            item=$(jq -c '. + {full_name:{S:"Test Student"},face_id:{S:"TEST-FACE"},s3_enroll_key:{S:"test/not-a-real-image.jpg"},consent_status:{S:"REVOKED"},consent_date:{S:"TEST"}}' <<< "$key")
        else
            item=$(jq -c --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '. + {full_name:{S:"Test Student"},timestamp:{S:$ts},confidence:{N:"98.45"},source_image:{S:"test/not-a-real-image.jpg"}}' <<< "$key")
        fi
        awsr dynamodb put-item --table-name "$t" --item "$item" --condition-expression 'attribute_not_exists(#pk)' --expression-attribute-names "$(jq -nc --arg pk "$pk" '{"#pk":$pk}')" >/dev/null || return 2
        created=1
        d=$(fetch dynamodb get-item --table-name "$t" --key "$key" --consistent-read) || return 2
        if jq -e --argjson expected "$item" '.Item == $expected' <<< "$d" >/dev/null; then
            echo "$t: Read-back matches expected item."
        else
            echo "$t: Read-back mismatch. Expected: $item; Actual: $d" >&2
            rc=1
        fi
        awsr dynamodb delete-item --table-name "$t" --key "$key" >/dev/null || return 2
        created=0
        d=$(fetch dynamodb get-item --table-name "$t" --key "$key" --consistent-read) || return 2
        # AWS CLI may suppress the empty JSON response when no item exists.
        if [[ -z "${d//[[:space:]]/}" ]]; then d='{}'; fi
        if jq -e 'type == "object" and (has("Item") | not)' <<< "$d" >/dev/null; then
            echo "$t: Deletion confirmed."
        else
            echo "$t: Deletion verification failed: $d" >&2
            rc=1
        fi
        echo "$t: PutItem / GetItem / DeleteItem checked."
    done
    return "$rc"
)
printf 'FaceAttendance | Region: %s | Run: %s\n' "$REGION" "$RUN_ID"
run 'TC01 IAM LabRole' check_iam
run 'TC02 S3 buckets and region' check_buckets
run 'TC03 S3 folders' check_folders
run 'TC04 S3 security' check_s3_security
run 'TC05 S3 upload/download/delete' check_s3_io
run 'TC06 Resource tags' check_tags
run 'TC07 KMS key' check_kms
run 'TC08 KMS encrypt/decrypt' check_kms_crypto
run 'TC09 DynamoDB schema and capacity' check_db_schema
run 'TC10 DynamoDB KMS integration' check_db_kms
run 'TC11 DynamoDB PITR configuration' check_pitr
run 'TC12 DynamoDB put/get/delete' check_db_io
printf '\n===== SUMMARY =====\nPASS: %d\nFAIL: %d\nBLOCKED: %d\nTOTAL: %d\n' "$PASS" "$FAIL" "$BLOCKED" "$((PASS+FAIL+BLOCKED))"
(( FAIL == 0 && BLOCKED == 0 ))

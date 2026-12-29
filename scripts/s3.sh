# Sourced by scripts/backup.sh and scripts/restore-test.sh: a few S3 calls with curl's own AWS
# request signing (Signature Version 4), so the server needs no AWS command-line tool.
# The key never appears in a command line: curl reads it from a file only this user can read.

setting() { # setting NAME: the environment wins, else the value in .env, read as text
    eval "value=\${$1:-}"
    if [ -z "$value" ] && [ -f .env ]; then
        value=$(sed -n "s/^$1=//p" .env | tail -n 1 | sed "s/^'\(.*\)'\$/\1/; s/^\"\(.*\)\"\$/\1/")
    fi
    printf '%s' "$value"
}

s3_init() {
    bucket=$(setting NOCAP_BACKUP_BUCKET)
    key_id=$(setting NOCAP_BACKUP_KEY_ID)
    secret=$(setting NOCAP_BACKUP_SECRET)
    if [ -z "$bucket" ] || [ -z "$key_id" ] || [ -z "$secret" ]; then
        echo "Set NOCAP_BACKUP_BUCKET, NOCAP_BACKUP_KEY_ID and NOCAP_BACKUP_SECRET in .env (docs/DEPLOY.md)" >&2
        exit 1
    fi
    s3_base=$(setting NOCAP_BACKUP_URL)
    s3_base=${s3_base:-https://$bucket.s3.eu-central-1.amazonaws.com}
    s3_config=$(mktemp)
    chmod 600 "$s3_config"
    printf 'user = "%s:%s"\naws-sigv4 = "aws:amz:eu-central-1:s3"\nsilent\nshow-error\nfail-with-body\n' \
        "$key_id" "$secret" >"$s3_config"
}

s3_curl() { curl -K "$s3_config" --max-time 600 "$@"; }

s3_put() { # s3_put KEY FILE
    s3_curl -o /dev/null -T "$2" \
        -H "x-amz-content-sha256: $(sha256sum "$2" | cut -d ' ' -f 1)" \
        -H "x-amz-server-side-encryption: AES256" \
        "$s3_base/$1"
}

s3_get() { # s3_get KEY FILE
    s3_curl -o "$2" -H "x-amz-content-sha256: $empty_sha" "$s3_base/$1"
}

s3_delete() { # s3_delete KEY
    s3_curl -o /dev/null -X DELETE -H "x-amz-content-sha256: $empty_sha" "$s3_base/$1"
}

s3_list() { # s3_list PREFIX: one key per line (up to 1000; one backup a day needs far fewer)
    s3_curl -H "x-amz-content-sha256: $empty_sha" "$s3_base/?list-type=2&prefix=$1" |
        grep -o '<Key>[^<]*</Key>' | sed 's/<Key>//; s#</Key>##'
}

empty_sha=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
s3_init
trap 'rm -f "$s3_config"' EXIT

#!/bin/bash
set -euo pipefail

PROJECT_ROOT=$(pwd)
if [ -n "${1:-}" ]; then
    RAW_VERSION="${1#v}"
else
    RAW_VERSION=$(python3 -c "import re; text = open('pyproject.toml').read(); m = re.search(r'^version\s*=\s*[\"\x27]([^\"\x27]+)[\"\x27]', text, re.M); print(m.group(1) if m else '')")
fi

if [ -z "$RAW_VERSION" ]; then
    echo "ERROR: Could not determine version." >&2
    exit 1
fi

DEB_VERSION="${RAW_VERSION/-/\~}"
RPM_VERSION="${RAW_VERSION%%-*}"
if [[ "$RAW_VERSION" == *-* ]]; then
    RPM_RELEASE="0.1.${RAW_VERSION#*-}"
else
    RPM_RELEASE="1"
fi

DEB_DIR="packaging/deb"
RPM_DIR="packaging/rpm"
DIST_DIR="dist"
STAGING_DIR=$(mktemp -d)
trap 'rm -rf "$STAGING_DIR"' EXIT

echo "Building version $RAW_VERSION..."
mkdir -p "$DIST_DIR"

# --- BUILD DEB ---
echo "--- Building DEB Package ---"
if command -v dpkg-deb >/dev/null 2>&1; then
    DEB_STAGE="$STAGING_DIR/deb"
    mkdir -p "$DEB_STAGE/DEBIAN" "$DEB_STAGE/usr/bin" "$DEB_STAGE/usr/lib/python3/dist-packages/migasfree_connect"
    cp "$DEB_DIR/DEBIAN/control" "$DEB_STAGE/DEBIAN/control"
    sed -i "s/^Version: .*/Version: $DEB_VERSION/" "$DEB_STAGE/DEBIAN/control"

    cat <<EOF > "$DEB_STAGE/usr/bin/migasfree-connect"
#!/usr/bin/python3
from migasfree_connect.cli import main
if __name__ == "__main__":
    main()
EOF
    cp -r migasfree_connect/* "$DEB_STAGE/usr/lib/python3/dist-packages/migasfree_connect/"
    find "$DEB_STAGE" -name "__pycache__" -type d -exec rm -rf {} +

    chmod 755 "$DEB_STAGE/usr/bin/migasfree-connect"
    dpkg-deb --root-owner-group --build "$DEB_STAGE" "$DIST_DIR"
else
    echo "dpkg-deb not found. Skipping DEB build."
fi

# --- BUILD RPM ---
echo "--- Building RPM Package ---"
if command -v rpmbuild >/dev/null 2>&1; then
    RPM_STAGE="$STAGING_DIR/rpm"
    mkdir -p "$RPM_STAGE"/{SOURCES,BUILD,RPMS,SRPMS}

    TAR_DIR="migasfree-connect-$RPM_VERSION"
    mkdir -p "$STAGING_DIR/$TAR_DIR"
    cp -r migasfree_connect pyproject.toml "$STAGING_DIR/$TAR_DIR/"
    find "$STAGING_DIR/$TAR_DIR" -name "__pycache__" -type d -exec rm -rf {} +
    tar czf "$RPM_STAGE/SOURCES/migasfree-connect-$RPM_VERSION.tar.gz" -C "$STAGING_DIR" "$TAR_DIR"

    rpmbuild \
        --define "_topdir $RPM_STAGE" \
        --define "version $RPM_VERSION" \
        --define "release_num $RPM_RELEASE" \
        -bb "$PROJECT_ROOT/$RPM_DIR/SPECS/migasfree-connect.spec"

    cp "$RPM_STAGE"/RPMS/noarch/*.rpm "$DIST_DIR/"
else
    echo "rpmbuild not found. Skipping RPM build."
fi

echo "✅ Build complete. Packages in $DIST_DIR/"
ls -l "$DIST_DIR/"

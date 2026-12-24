# ホスト上の検査でも同じパッケージを使い、Fontconfig 設定と代替フォントを維持する。
FROM scratch AS archives
COPY *.deb /packages/

FROM ubuntu:26.04 AS installed
COPY packages.sha256 installed.sha256 verify.sh /opt/katana-fonts/
RUN --mount=type=bind,from=archives,source=/packages,target=/packages \
    cd /packages && sha256sum --strict --check /opt/katana-fonts/packages.sha256 && \
    dpkg --install fonts-ipafont-gothic.deb fonts-ipafont-mincho.deb fonts-noto-cjk.deb && \
    bash /opt/katana-fonts/verify.sh

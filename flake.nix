{
  description = "GL.iNet Comet (RM1) firmware reverse engineering environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      supportedSystems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
    in
    {
      devShells = forAllSystems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          baseInputs = with pkgs; [
            # Firmware analysis
            binwalk
            squashfsTools
            dtc

            # Binary analysis
            file
            xxd
            hexdump

            # Core POSIX utilities (explicit for minimal container images)
            coreutils
            findutils
            gnugrep
            gnused
            gawk
            diffutils
            gzip

            # General utilities
            curl
            jq

            # Version control and GitHub
            git
            gh

            # Device extraction & serial hardware interaction
            sshpass
            openssh
            picocom

            # Development
            shellcheck
            uv
            ruff
            mypy

            # Python interpreter only — packages managed by uv (pyproject.toml + uv.lock)
            # Run Python commands via: uv run python3 scripts/...
            # Run tests via: uv run pytest
            python311
          ] ++ pkgs.lib.optionals pkgs.stdenv.isLinux [
            # Linux-only hardware & RE tools
            rkdeveloptool
            sigrok-cli
            ghidra
          ];
        in
        {
          default = pkgs.mkShell {
            buildInputs = baseInputs;

            shellHook = ''
              echo "GL.iNet Comet (RM1) reverse engineering environment"
              echo "Firmware URL: https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.7.2-1128-1764344791.img"
            '';
          };

          # Optional Docker client shell: nix develop .#docker
          # Requires explicit daemon URL in .claude/docker-config.toml (never committed).
          docker = pkgs.mkShell {
            buildInputs = baseInputs ++ [ pkgs.docker-client ];

            shellHook = ''
              echo "GL.iNet Comet (RM1) reverse engineering environment (Docker client enabled)"
              echo "Configure daemon URL in .claude/docker-config.toml and verify with:"
              echo "  uv run python3 scripts/container_run.py --check"
            '';
          };
        });
    };
}

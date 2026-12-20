<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Command;

use OCA\LabExchangeDav\Scope\ScopeStore;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Input\InputOption;
use Symfony\Component\Console\Output\OutputInterface;

class RevokeScope extends Command {
	public function __construct(private ScopeStore $scopes) {
		parent::__construct();
	}

	protected function configure(): void {
		$this->setName('lab_exchange_dav:revoke')
			->setDescription('Revoke one exact exchange DAV scope')
			->addOption('user', null, InputOption::VALUE_REQUIRED, 'Bound Nextcloud/DAV user')
			->addOption('host-url', null, InputOption::VALUE_REQUIRED, 'Exact https://exchange-dav-<sid>.<namespace>.svc:8443/<user>')
			->addOption('root', null, InputOption::VALUE_REQUIRED, 'Exact /<storage_id> root');
	}

	protected function execute(InputInterface $input, OutputInterface $output): int {
		try {
			$user = (string)$input->getOption('user');
			$host = (string)$input->getOption('host-url');
			$root = (string)$input->getOption('root');
			$removed = $this->scopes->revoke($user, $host, $root);
			$output->writeln($removed ? 'Revoked exchange DAV scope for ' . $user : 'No matching exchange DAV scope for ' . $user);
			return Command::SUCCESS;
		} catch (\Throwable $e) {
			$output->writeln('<error>' . $e->getMessage() . '</error>');
			return Command::FAILURE;
		}
	}
}

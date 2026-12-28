// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title BaseTipJar
/// @notice Minimal ETH tip jar for Base Mainnet and Base Sepolia.
/// @dev Tips are recorded per sender. Only the deployer can withdraw, and
///      withdrawal uses a reentrancy guard plus a checks-effects-interactions
///      balance read before the external call. The owner cannot be changed.
contract BaseTipJar {
    address public immutable owner;

    /// @notice Sum of ETH tipped through tip() or receive().
    uint256 public totalTips;

    /// @notice ETH tipped by each sender.
    mapping(address => uint256) public tipsOf;

    uint256 private _locked = 1;

    event TipReceived(address indexed from, uint256 amount, string note);
    event Withdrawn(address indexed to, uint256 amount);

    error NotOwner();
    error ZeroAmount();
    error ZeroAddress();
    error TransferFailed();
    error ReentrantCall();
    error NoteTooLong();

    modifier nonReentrant() {
        if (_locked != 1) revert ReentrantCall();
        _locked = 2;
        _;
        _locked = 1;
    }

    constructor() {
        owner = msg.sender;
    }

    /// @notice Accept a plain ETH transfer as a tip with an empty note.
    receive() external payable {
        _recordTip("");
    }

    /// @notice Tip the jar and attach a short note.
    /// @param note Optional message, at most 280 bytes.
    function tip(string calldata note) external payable {
        if (bytes(note).length > 280) revert NoteTooLong();
        _recordTip(note);
    }

    function _recordTip(string memory note) private {
        if (msg.value == 0) revert ZeroAmount();
        tipsOf[msg.sender] += msg.value;
        totalTips += msg.value;
        emit TipReceived(msg.sender, msg.value, note);
    }

    /// @notice Withdraw the full jar balance to `to`. Owner only.
    function withdraw(address payable to) external nonReentrant {
        if (msg.sender != owner) revert NotOwner();
        if (to == address(0)) revert ZeroAddress();

        uint256 amount = address(this).balance;
        if (amount == 0) revert ZeroAmount();

        (bool ok, ) = to.call{value: amount}("");
        if (!ok) revert TransferFailed();

        emit Withdrawn(to, amount);
    }
}
